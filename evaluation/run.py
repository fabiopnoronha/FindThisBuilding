"""Run black-box investigations. Labels never cross the API boundary."""

import argparse
import json
import os
import time
import unicodedata
from pathlib import Path
from statistics import mean

import httpx

ROOT = Path(__file__).parent


def canonical(value):
    return (
        unicodedata.normalize("NFKD", str(value))
        .encode("ascii", "ignore")
        .lower()
        .strip()
    )


def investigate(client, inputs, caption, images, mode):
    body = {key: inputs[key] for key in ("text", "clues", "urls") if key in inputs}
    if inputs.get("caption"):
        body["text"] = caption
    files = images if inputs.get("screenshots") else []
    if inputs.get("screenshots") and not files:
        return None
    response = client.post(
        "investigations", json=dict(**body, mode=mode, defer=bool(files))
    )
    path = "investigations/" + response.raise_for_status().json()["investigation_id"]
    try:
        for image in files:
            with image.open("rb") as file:
                client.post(
                    path + "/evidence?defer=true", files={"file": file}
                ).raise_for_status()
        if files:
            client.post(path + "/retry", json={}).raise_for_status()
        deadline = time.monotonic() + 640
        while time.monotonic() < deadline:
            data = client.get(path).raise_for_status().json()
            if data["status"] == "failed":
                raise RuntimeError(data["warnings"])
            if data["status"] == "completed":
                return data
            time.sleep(0.3)
        raise TimeoutError(path)
    finally:
        client.delete(path).raise_for_status()


def evaluate(result, expected, must_abstain):
    candidates = result["candidates"]
    names = {canonical(n) for n in [expected["name"], *expected.get("aliases", [])]}

    def correct(candidate):
        return canonical(candidate["building_name"]) in names and all(
            canonical(candidate["address"].get(k)) == canonical(expected[k])
            for k in ["street", "number", "city", "state"]
        )

    first = result["result"] or {}
    addr = first.get("address", {})
    number = addr.get("number") == expected["number"]
    exact = all(
        canonical(addr.get(k)) == canonical(expected[k])
        for k in ["street", "number", "neighborhood", "city", "state"]
    )
    one = bool(first and correct(first))
    abstain = first.get("verification_status", "inconclusive") == "inconclusive"
    return dict(
        first=first.get("building_name"),
        street=addr.get("street"),
        number=addr.get("number"),
        confidence=first.get("confidence_score", 0),
        coverage=first.get("evidence_coverage", 0),
        top1=one,
        top3=any(correct(c) for c in candidates[:3]),
        exact_address=exact,
        street_number=number,
        inconclusive=abstain,
        false_positive=not abstain and (not one or must_abstain),
        seconds=result["processing_time_seconds"],
        usd=result["research_cost"],
        warnings=result["warnings"],
    )


def metrics(rows):
    stats = {
        key: mean(float(r[key]) for r in rows)
        for key in [
            "top1",
            "top3",
            "exact_address",
            "street_number",
            "inconclusive",
            "false_positive",
            "seconds",
            "usd",
        ]
    }
    bins = []
    for low, high in [(0, 60), (60, 80), (80, 95), (95, 101)]:
        group = [r for r in rows if r["first"] and low <= r["confidence"] < high]
        if group:
            bins.append(
                dict(
                    lower_bound=low,
                    count=len(group),
                    mean_confidence=mean(r["confidence"] / 100 for r in group),
                    observed=mean(float(r["top1"]) for r in group),
                )
            )
    return dict(**stats, calibration=bins)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default="http://127.0.0.1:3000/api/v1/")
    parser.add_argument(
        "--mode", choices=["quick", "deep", "advanced"], default="quick"
    )
    parser.add_argument("--cases", type=Path, default=ROOT / "cases.json")
    parser.add_argument(
        "--metrics",
        action="store_true",
        help="Use only for a reviewed dataset of real independent cases",
    )
    args = parser.parse_args()
    headers = (
        {"Authorization": "Bearer " + os.environ["APP_TOKEN"]}
        if os.getenv("APP_TOKEN")
        else {}
    )
    rows = []
    with httpx.Client(
        base_url=args.api, headers=headers, timeout=60, trust_env=False
    ) as client:
        for case in json.loads(args.cases.read_text(encoding="utf-8")):
            images = sorted(
                p
                for p in (ROOT / "private" / case["id"]).glob("*")
                if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".heic", ".webp"}
            )
            for label, inputs in case["tests"].items():
                result = investigate(
                    client, inputs, case.get("caption", ""), images, args.mode
                )
                if result is None:
                    print(case["id"], label, "SKIPPED: no screenshots")
                    continue
                row = evaluate(
                    result, case["expected"], label in case.get("must_abstain", [])
                )
                rows.append(row)
                print(
                    case["id"], label, json.dumps(row, ensure_ascii=False), flush=True
                )
    if args.metrics and rows:
        print(json.dumps(metrics(rows), indent=2))
