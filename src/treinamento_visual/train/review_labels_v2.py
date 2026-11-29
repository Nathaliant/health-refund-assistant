"""Objetivo: revisar semanticamente as regiões anotadas no Label Studio.

Entradas: sessão Playwright autenticada, imagem das tarefas e modelo LM Studio local.
Processamento: coleta anotações, amplia cada região e valida rótulo e transcrição.
Saídas: relatório privado versionado e falha quando houver divergências.
"""

import argparse
import base64
import hashlib
import io
import json
import math
import os
import sys
from pathlib import Path
from typing import Any, Callable

import requests

from anotacao_documentos.cli import ROTULOS


ROOT = Path(__file__).resolve().parents[3]
DEFAULT_URL = "http://localhost:8080"
DEFAULT_MODEL_URL = "http://127.0.0.1:1235/v1"
DEFAULT_MODEL = "qwen2.5-vl-7b-instruct"
REPORT = ROOT / "data" / "treinamento" / "revisoes" / "visual_v2" / "revisao.json"
PROFILE = ROOT / "data" / "treinamento" / "label_studio" / "playwright-profile"


def extrair_regioes(annotation: dict[str, Any]) -> list[dict[str, Any]]:
    """Associa caixa e transcrição pelo identificador da região."""
    boxes: dict[str, dict[str, Any]] = {}
    texts: dict[str, list[str]] = {}
    for item in annotation.get("result", []):
        if item.get("type") == "rectanglelabels":
            boxes[item["id"]] = item
        elif item.get("type") == "textarea":
            texts[item["id"]] = item["value"]["text"]
    regions = []
    for region_id, box in boxes.items():
        labels = box["value"].get("rectanglelabels", [])
        transcription = texts.get(region_id, [])
        if len(labels) != 1:
            raise ValueError(f"A região {region_id} deve ter exatamente um rótulo.")
        regions.append({
            "id": region_id,
            "rotulo": labels[0],
            "transcricao": transcription[0] if transcription else "",
            "bbox_percentual": [
                box["value"]["x"],
                box["value"]["y"],
                box["value"]["width"],
                box["value"]["height"],
            ],
        })
    return regions


def assinatura_coleta(tasks: list[dict[str, Any]]) -> str:
    """Gera um identificador estável para impedir revisão antiga do dataset."""
    normalizado = []
    for task in sorted(tasks, key=lambda item: item["id"]):
        annotation = (task.get("annotations") or [{}])[-1]
        normalizado.append({
            "task_id": task["id"],
            "documento": task["data"]["documento"],
            "pagina": task["data"]["pagina"],
            "regions": extrair_regioes(annotation),
        })
    encoded = json.dumps(
        normalizado, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _imagem_data_uri(image_bytes: bytes) -> str:
    from PIL import Image

    with Image.open(io.BytesIO(image_bytes)) as image:
        output = io.BytesIO()
        image_format = image.format or "PNG"
        image.save(output, format=image_format)
    return (
        f"data:image/{image_format.lower()};base64,"
        f"{base64.b64encode(output.getvalue()).decode('ascii')}"
    )


def _recorte_data_uri(image_bytes: bytes, bbox: list[float]) -> str:
    from PIL import Image

    with Image.open(io.BytesIO(image_bytes)) as image:
        width, height = image.size
        x, y, box_width, box_height = bbox
        left = max(0, round(x * width / 100))
        top = max(0, round(y * height / 100))
        right = min(width, round((x + box_width) * width / 100))
        bottom = min(height, round((y + box_height) * height / 100))
        crop = image.crop((left, top, right, bottom))
        scale = max(1, min(4, 1200 / max(1, crop.width)))
        crop = crop.resize(
            (max(1, round(crop.width * scale)), max(1, round(crop.height * scale)))
        )
        output = io.BytesIO()
        crop.convert("RGB").save(output, format="PNG")
    return "data:image/png;base64," + base64.b64encode(output.getvalue()).decode("ascii")


def _extrair_json(content: str) -> dict[str, Any]:
    return _validar_resposta_json(_decodificar_json(content))


def _decodificar_json(content: str) -> Any:
    start = content.find("{")
    list_start = content.find("[")
    if list_start >= 0 and (start < 0 or list_start < start):
        start = list_start
    if start < 0:
        raise ValueError("O modelo local não retornou JSON.")
    try:
        data, _ = json.JSONDecoder().raw_decode(content[start:])
    except json.JSONDecodeError as error:
        raise ValueError("O modelo local retornou JSON inválido.") from error
    return data


def _validar_resposta_json(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("A resposta do modelo não é um objeto.")
    if set(data) != {
        "rotulo_correto", "rotulo_sugerido", "transcricao_bate",
        "confianca", "motivo",
    }:
        raise ValueError("A resposta do modelo não segue o contrato v2.")
    if data["rotulo_sugerido"] not in ROTULOS | {"incerto"}:
        raise ValueError("O modelo sugeriu um rótulo inválido.")
    if not isinstance(data["rotulo_correto"], bool) or not isinstance(
        data["transcricao_bate"], bool
    ):
        raise ValueError("A resposta do modelo contém flags inválidas.")
    confidence = data["confianca"]
    if (
        not isinstance(confidence, (int, float))
        or isinstance(confidence, bool)
        or not math.isfinite(confidence)
    ):
        raise ValueError("A confiança do modelo é inválida.")
    data["confianca"] = max(0.0, min(1.0, float(confidence)))
    if not isinstance(data["motivo"], str):
        raise ValueError("O motivo do modelo é inválido.")
    return data


def _extrair_respostas_tarefa(
    content: str,
    regions: list[dict[str, Any]],
    *,
    exigir_todas: bool = True,
) -> dict[str, dict[str, Any]]:
    data = _decodificar_json(content)
    if isinstance(data, dict):
        data = data.get("regions")
    if not isinstance(data, list):
        raise ValueError("A resposta da tarefa não contém uma lista de regiões.")
    expected = {region["id"] for region in regions}
    reviews = {}
    for item in data:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise ValueError("Uma região da resposta não possui identificador.")
        region = dict(item)
        region_id = region.pop("id")
        if region_id not in expected:
            continue
        reviews[region_id] = _validar_resposta_json(region)
    if exigir_todas and set(reviews) != expected:
        raise ValueError("O modelo não devolveu todas as regiões da tarefa.")
    return reviews


def _resultado_aprovado(item: dict[str, Any]) -> bool:
    same_label = item["rotulo_sugerido"] == item["rotulo"]
    if not same_label:
        return False
    return (
        item["rotulo_correto"]
        and item["rotulo_sugerido"] != "incerto"
        and item["confianca"] >= 0.75
    )


def revisar_regiao(
    image_bytes: bytes,
    region: dict[str, Any],
    *,
    base_url: str,
    model: str,
    post: Callable[..., requests.Response] = requests.post,
) -> dict[str, Any]:
    """Envia a página e o recorte da região ao modelo visual local."""
    labels = ", ".join(sorted(ROTULOS))
    prompt = (
        "Revise uma única região anotada em documento fiscal. "
        "A primeira imagem é a página completa e a segunda é o recorte ampliado. "
        "Use o contexto visual, incluindo os títulos próximos, para confirmar o tipo "
        "semântico. Não valide somente o formato do texto.\n"
        f"Rótulo humano: {region['rotulo']}\n"
        f"Transcrição humana: {region['transcricao']}\n"
        f"Rótulos permitidos: {labels}, incerto.\n"
        "Responda somente JSON com as chaves rotulo_correto, rotulo_sugerido, "
        "transcricao_bate, confianca e motivo. "
        "rotulo_correto deve ser true somente quando o rótulo humano identifica "
        "corretamente o significado visível. "
        "transcricao_bate deve ser true somente quando a transcrição coincide "
        "literalmente com o texto visível."
    )
    payload = {
        "model": model,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {
                    "type": "image_url",
                    "image_url": {"url": _imagem_data_uri(image_bytes)},
                },
                {
                    "type": "image_url",
                    "image_url": {
                        "url": _recorte_data_uri(
                            image_bytes, region["bbox_percentual"]
                        )
                    },
                },
            ],
        }],
        "temperature": 0.0,
        "top_p": 0.9,
        "max_tokens": 300,
        "stream": False,
    }
    response = post(
        f"{base_url.rstrip('/')}/chat/completions",
        json=payload,
        timeout=180,
    )
    response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"]
    return _extrair_json(content)


def revisar_tarefa(
    image_bytes: bytes,
    regions: list[dict[str, Any]],
    *,
    base_url: str,
    model: str,
    post: Callable[..., requests.Response] = requests.post,
) -> dict[str, dict[str, Any]]:
    """Revisa todas as regiões de uma página em uma única chamada local."""
    labels = ", ".join(sorted(ROTULOS))
    catalog = [
        {
            "id": region["id"],
            "rotulo_humano": region["rotulo"],
            "transcricao_humana": region["transcricao"],
            "numero_do_recorte": index,
        }
        for index, region in enumerate(regions, start=1)
    ]
    prompt = (
        "Revise regiões anotadas em um documento fiscal. "
        "A primeira imagem é a página completa. Depois vem um recorte ampliado "
        "por região, na ordem informada no catálogo. Use o título e o contexto "
        "próximo de cada recorte para identificar o significado semântico. "
        "Não valide somente o formato do texto.\n"
        f"Rótulos permitidos: {labels}, incerto.\n"
        f"Catálogo: {json.dumps(catalog, ensure_ascii=False)}\n"
        "Responda somente JSON com a forma "
        '{"regions":[{"id":"...","rotulo_correto":true,'
        '"rotulo_sugerido":"...","transcricao_bate":true,'
        '"confianca":0.0,"motivo":"curto"}]}. '
        "rotulo_correto deve ser true somente quando o rótulo humano identifica "
        "corretamente o significado visível; transcricao_bate, somente quando a "
        "transcrição coincide literalmente."
    )
    content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
    content.append({
        "type": "image_url",
        "image_url": {"url": _imagem_data_uri(image_bytes)},
    })
    for region in regions:
        content.append({
            "type": "image_url",
            "image_url": {
                "url": _recorte_data_uri(
                    image_bytes, region["bbox_percentual"]
                )
            },
        })
    response = post(
        f"{base_url.rstrip('/')}/chat/completions",
        json={
            "model": model,
            "messages": [{"role": "user", "content": content}],
            "temperature": 0.0,
            "top_p": 0.9,
            "max_tokens": max(2048, len(regions) * 320),
            "stream": False,
        },
        timeout=300,
    )
    response.raise_for_status()
    model_content = response.json()["choices"][0]["message"]["content"]
    reviews = _extrair_respostas_tarefa(
        model_content, regions, exigir_todas=False
    )
    for region in regions:
        if region["id"] not in reviews:
            reviews[region["id"]] = revisar_regiao(
                image_bytes,
                region,
                base_url=base_url,
                model=model,
                post=post,
            )
    return reviews


def revisar_tasks(
    tasks: list[dict[str, Any]],
    image_loader: Callable[[dict[str, Any]], bytes],
    *,
    base_url: str = DEFAULT_MODEL_URL,
    model: str = DEFAULT_MODEL,
    post: Callable[..., requests.Response] = requests.post,
) -> dict[str, Any]:
    """Revisa todas as regiões de uma coleta Playwright."""
    report_items = []
    for task in sorted(tasks, key=lambda item: item["id"]):
        print(f"Revisando tarefa {task['id']}...", flush=True)
        annotations = task.get("annotations") or []
        if len(annotations) != 1:
            raise ValueError(f"A tarefa {task['id']} deve ter uma anotação.")
        image_bytes = image_loader(task)
        regions = extrair_regioes(annotations[0])
        reviews = revisar_tarefa(
            image_bytes, regions, base_url=base_url, model=model, post=post
        )
        for region in regions:
            review = reviews[region["id"]]
            report_items.append({
                "task_id": task["id"],
                "region_id": region["id"],
                **region,
                **review,
            })
        print(f"Tarefa {task['id']}: {len(regions)} regiões revisadas.", flush=True)
    approved = all(_resultado_aprovado(item) for item in report_items)
    return {
        "versao": "visual-v2",
        "fonte": "Label Studio via Playwright",
        "modelo": model,
        "assinatura": assinatura_coleta(tasks),
        "aprovado": approved,
        "regioes": report_items,
        "divergencias": [item for item in report_items if not _resultado_aprovado(item)],
    }


def coletar_com_playwright(
    url: str,
    project_id: int,
    profile: Path,
) -> tuple[list[dict[str, Any]], dict[int, bytes]]:
    """Coleta tarefas autenticadas por Playwright e mantém as imagens privadas."""
    from playwright.sync_api import sync_playwright

    token = os.getenv("LABEL_STUDIO_API_TOKEN", "").strip()
    headless = os.getenv("PLAYWRIGHT_HEADLESS", "").lower() in {
        "1", "true", "yes"
    } or sys.platform != "darwin"
    with sync_playwright() as playwright:
        browser_options: dict[str, Any] = {
            "headless": headless,
        }
        if sys.platform == "darwin":
            browser_options["channel"] = "chrome"
        context = playwright.chromium.launch_persistent_context(
            user_data_dir=str(profile),
            **browser_options,
        )
        page = context.pages[0] if context.pages else context.new_page()
        page.goto(f"{url.rstrip('/')}/projects/{project_id}/data")
        if "/user/login" in page.url and not token and headless:
            context.close()
            raise ValueError(
                "No navegador headless, defina LABEL_STUDIO_API_TOKEN "
                "ou reutilize um perfil autenticado."
            )
        if "/user/login" in page.url and not token:
            print("Faça login no navegador e volte ao terminal; a coleta continuará.")
            page.wait_for_url(
                f"{url.rstrip('/')}/projects/{project_id}/data**",
                timeout=600_000,
            )
        tasks = page.evaluate(
            """
            async ({projectId, token}) => {
              const headers = token ? {"Authorization": `Token ${token}`} : {};
              const response = await fetch(
                `/api/projects/${projectId}/tasks/?page=1&page_size=100`,
                {headers}
              );
              if (!response.ok) throw new Error(`Label Studio HTTP ${response.status}`);
              return response.json();
            }
            """,
            {"projectId": project_id, "token": token},
        )
        if not isinstance(tasks, list):
            tasks = tasks.get("results", [])
        images = {}
        for task in tasks:
            encoded = page.evaluate(
                """
                async ({url, token}) => {
                  const headers = token ? {"Authorization": `Token ${token}`} : {};
                  const response = await fetch(url, {headers});
                  if (!response.ok) throw new Error(`Imagem HTTP ${response.status}`);
                  const blob = await response.blob();
                  return await new Promise((resolve, reject) => {
                    const reader = new FileReader();
                    reader.onload = () => resolve(String(reader.result).split(',')[1]);
                    reader.onerror = () => reject(reader.error);
                    reader.readAsDataURL(blob);
                  });
                }
                """,
                {"url": task["data"]["image"], "token": token},
            )
            images[task["id"]] = base64.b64decode(encoded)
        context.close()
    return tasks, images


def revisar(
    url: str,
    project_id: int,
    profile: Path,
    report: Path,
    base_url: str,
    model: str,
) -> int:
    tasks, images = coletar_com_playwright(url, project_id, profile)
    if not tasks:
        raise ValueError("Nenhuma tarefa foi encontrada pelo Playwright.")
    result = revisar_tasks(
        tasks,
        lambda task: images[task["id"]],
        base_url=base_url,
        model=model,
    )
    report.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = report.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    os.replace(temporary, report)
    print(
        f"Revisão visual v2: {len(result['regioes'])} regiões; "
        f"{len(result['divergencias'])} divergências; "
        f"{'aprovada' if result['aprovado'] else 'bloqueada'}."
    )
    return 0 if result["aprovado"] else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--project-id", type=int, default=1)
    parser.add_argument("--profile", type=Path, default=PROFILE)
    parser.add_argument("--report", type=Path, default=REPORT)
    parser.add_argument(
        "--base-url",
        default=os.getenv("LOCAL_VLM_BASE_URL", DEFAULT_MODEL_URL),
    )
    parser.add_argument(
        "--model",
        default=os.getenv("LOCAL_VLM_MODEL", DEFAULT_MODEL),
    )
    args = parser.parse_args()
    try:
        return revisar(
            args.url, args.project_id, args.profile, args.report,
            args.base_url, args.model,
        )
    except (
        OSError, ValueError, KeyError, TypeError, requests.RequestException
    ) as error:
        print(
            f"Não foi possível revisar as labels ({type(error).__name__}).",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
