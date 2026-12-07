import argparse
import json
from pathlib import Path


LABELS = ("demonstrated", "mention_only", "not_found")
DEFAULT_DATASET = Path(__file__).with_name("synthetic_cases.json")


def evaluate(dataset, predictions):
    cases = dataset["cases"]
    gold_by_id = {case["case_id"]: case for case in cases}
    if len(gold_by_id) != len(cases):
        raise ValueError("Dataset contains duplicate case IDs.")
    if any(case.get("gold_status") not in LABELS for case in cases):
        raise ValueError("Dataset contains an invalid gold_status.")
    prediction_by_id = {}
    for prediction in predictions:
        case_id = prediction.get("case_id")
        if case_id not in gold_by_id:
            raise ValueError(f"Unknown case_id: {case_id!r}")
        if case_id in prediction_by_id:
            raise ValueError(f"Duplicate prediction for case_id: {case_id}")
        status = prediction.get("predicted_status")
        if status not in LABELS:
            raise ValueError(
                f"Invalid predicted_status for {case_id}: {status!r}"
            )
        prediction_by_id[case_id] = prediction
    missing = set(gold_by_id) - set(prediction_by_id)
    if missing:
        raise ValueError(
            "Missing predictions for: " + ", ".join(sorted(missing))
        )

    confusion = {gold: {predicted: 0 for predicted in LABELS} for gold in LABELS}
    correct = 0
    exact_citations = 0
    supplied_citations = 0
    for case_id, case in gold_by_id.items():
        prediction = prediction_by_id[case_id]
        predicted = prediction["predicted_status"]
        gold = case["gold_status"]
        confusion[gold][predicted] += 1
        correct += gold == predicted
        citation = prediction.get("evidence", "")
        if not isinstance(citation, str):
            raise ValueError(f"Evidence must be a string for {case_id}")
        if citation:
            supplied_citations += 1
            exact_citations += citation.casefold() in case["text"].casefold()

    per_label = {}
    f1_scores = []
    for label in LABELS:
        true_positive = confusion[label][label]
        false_positive = sum(
            confusion[other][label] for other in LABELS if other != label
        )
        false_negative = sum(
            confusion[label][other] for other in LABELS if other != label
        )
        precision = (
            true_positive / (true_positive + false_positive)
            if true_positive + false_positive else 0.0
        )
        recall = (
            true_positive / (true_positive + false_negative)
            if true_positive + false_negative else 0.0
        )
        f1 = (
            2 * precision * recall / (precision + recall)
            if precision + recall else 0.0
        )
        per_label[label] = {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "support": sum(confusion[label].values()),
        }
        f1_scores.append(f1)

    count = len(cases)
    return {
        "dataset": dataset["dataset"],
        "evaluated_cases": count,
        "accuracy": round(correct / count, 4) if count else 0.0,
        "macro_f1": round(sum(f1_scores) / len(f1_scores), 4),
        "exact_citation_rate": (
            round(exact_citations / supplied_citations, 4)
            if supplied_citations else 0.0
        ),
        "supplied_citations": supplied_citations,
        "invalid_citations": supplied_citations - exact_citations,
        "per_label": per_label,
        "confusion_matrix": confusion,
        "limitations": (
            "Synthetic benchmark only. These metrics describe the supplied "
            "predictions and do not establish hiring suitability or real-world validity."
        ),
    }


def main():
    parser = argparse.ArgumentParser(
        description="Score predictions against the synthetic TalentMatch dataset."
    )
    parser.add_argument("--predictions", required=True, type=Path)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    predictions = json.loads(args.predictions.read_text(encoding="utf-8"))
    report = evaluate(dataset, predictions)
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)


if __name__ == "__main__":
    main()
