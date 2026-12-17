from collections import Counter
from typing import Any, Dict, List


CATEGORY_WEIGHTS = {
    "CARD_NUMBER": {"weight": 20, "severity": "Critical", "cap": 35},
    "CVV": {"weight": 20, "severity": "Critical", "cap": 35},
    "BANK_ACCOUNT": {"weight": 18, "severity": "Critical", "cap": 32},
    "SSN": {"weight": 20, "severity": "Critical", "cap": 35},
    "AADHAAR": {"weight": 18, "severity": "Critical", "cap": 32},
    "IP_OR_SECRET": {"weight": 20, "severity": "Critical", "cap": 35},
    "API_KEY": {"weight": 20, "severity": "Critical", "cap": 35},
    "AUTH_TOKEN": {"weight": 20, "severity": "Critical", "cap": 35},
    "PASSWORD": {"weight": 20, "severity": "Critical", "cap": 35},
    "PASSPORT": {"weight": 16, "severity": "Critical", "cap": 28},
    "PAN": {"weight": 14, "severity": "High", "cap": 26},
    "GSTIN": {"weight": 13, "severity": "High", "cap": 24},
    "VOTER_ID": {"weight": 14, "severity": "High", "cap": 24},
    "DRIVING_LICENCE": {"weight": 14, "severity": "High", "cap": 24},
    "IFSC": {"weight": 12, "severity": "High", "cap": 22},
    "UPI_ID": {"weight": 12, "severity": "High", "cap": 22},
    "MEDICAL_RECORD": {"weight": 15, "severity": "High", "cap": 26},
    "SIGNATURE_IMAGE": {"weight": 12, "severity": "High", "cap": 22},
    "EMPLOYEE_ID": {"weight": 10, "severity": "Medium", "cap": 18},
    "DATE_OF_BIRTH": {"weight": 10, "severity": "Medium", "cap": 18},
    "GENDER": {"weight": 4, "severity": "Low", "cap": 8},
    "CONFIDENTIAL_KEYWORD": {"weight": 10, "severity": "High", "cap": 20},
    "CUSTOM_PATTERN": {"weight": 12, "severity": "High", "cap": 24},
    "PHONE": {"weight": 8, "severity": "Medium", "cap": 18},
    "EMAIL": {"weight": 7, "severity": "Medium", "cap": 16},
    "ADDRESS": {"weight": 9, "severity": "Medium", "cap": 18},
    "PERSON": {"weight": 4, "severity": "Low", "cap": 12},
    "ORG": {"weight": 2, "severity": "Low", "cap": 6},
    "LOCATION": {"weight": 2, "severity": "Low", "cap": 6},
}


def calculate_privacy_risk(
    entities: List[Any],
    confidential_sections: List[Dict[str, Any]],
    is_encrypted: bool = False,
    is_redacted: bool = False,
) -> Dict[str, Any]:
    """
    Transparent, explainable privacy risk scoring engine (0-100).
    """
    active_entities = [
        e for e in entities
        if getattr(e, "review_status", "pending") != "false_positive"
    ]

    counts = Counter(getattr(e, "category", "OTHER") for e in active_entities)
    category_contributions: Dict[str, Dict[str, Any]] = {}
    base_points = 0.0

    for category, count in counts.items():
        cfg = CATEGORY_WEIGHTS.get(category, {"weight": 6, "severity": "Medium", "cap": 15})
        # Diminishing increment after first finding so diversity & severity matter more than simple repetition
        raw_pts = cfg["weight"] + max(0, count - 1) * (cfg["weight"] * 0.35)
        capped_pts = round(min(raw_pts, cfg["cap"]), 2)
        base_points += capped_pts
        category_contributions[category] = {
            "count": count,
            "severity": cfg["severity"],
            "unit_weight": cfg["weight"],
            "category_cap": cfg["cap"],
            "points_awarded": capped_pts,
        }

    # Combination risk: multiple distinct PII categories together increase identity-theft exposure
    distinct_pii_categories = len([c for c in counts if c not in {"ORG", "LOCATION"}])
    combination_bonus = 0.0
    if distinct_pii_categories >= 4:
        combination_bonus = 14.0
    elif distinct_pii_categories == 3:
        combination_bonus = 9.0
    elif distinct_pii_categories == 2:
        combination_bonus = 4.0

    # Confidential section density bonus
    section_bonus = round(min(len(confidential_sections) * 3.0, 12.0), 2)

    # Encryption & redaction mitigation adjustments
    unencrypted_exposure = 8.0 if (not is_encrypted and len(active_entities) > 0) else 0.0
    redaction_mitigation = -20.0 if is_redacted else 0.0

    raw_total = base_points + combination_bonus + section_bonus + unencrypted_exposure + redaction_mitigation
    final_score = round(max(0.0, min(100.0, raw_total)), 1)

    if final_score >= 75:
        risk_level = "Critical"
    elif final_score >= 50:
        risk_level = "High"
    elif final_score >= 25:
        risk_level = "Medium"
    else:
        risk_level = "Low"

    recommendations: List[str] = []
    critical_found = [c for c in counts if CATEGORY_WEIGHTS.get(c, {}).get("severity") == "Critical"]
    if critical_found:
        recommendations.append(
            f"Immediately redact critical identifiers ({', '.join(sorted(critical_found))}) before any external distribution."
        )
    if any(c in counts for c in ("EMAIL", "PHONE", "ADDRESS", "PERSON")):
        recommendations.append(
            "Review detected personal contact details in the Redaction Studio and permanently strip unnecessary PII."
        )
    if not is_encrypted and final_score >= 25:
        recommendations.append(
            "Encrypt this document with AES-256-GCM and a strong password in the Encryption Center."
        )
    if confidential_sections:
        recommendations.append(
            f"Inspect {len(confidential_sections)} flagged confidential section(s) and restrict sharing to expiring read-only links."
        )
    if not recommendations:
        recommendations.append("No high-risk PII detected, though manual review is advised as automated detection is not 100% accurate.")

    summary = (
        f"Detected {len(active_entities)} sensitive item(s) across {len(counts)} category/categories "
        f"and {len(confidential_sections)} confidential section(s). "
        f"Calculated transparent risk score: {final_score}/100 ({risk_level})."
    )

    breakdown = {
        "formula": "Final Score = clamp(0, 100, Base Category Points + Combination Exposure + Confidential Sections + Encryption Exposure - Redaction Mitigation)",
        "total_active_entities": len(active_entities),
        "base_category_points": round(base_points, 2),
        "combination_exposure_points": combination_bonus,
        "distinct_pii_categories": distinct_pii_categories,
        "confidential_sections_points": section_bonus,
        "unencrypted_exposure_points": unencrypted_exposure,
        "redaction_mitigation_points": redaction_mitigation,
        "category_breakdown": category_contributions,
        "thresholds": {
            "Low": "0 - 24.9",
            "Medium": "25.0 - 49.9",
            "High": "50.0 - 74.9",
            "Critical": "75.0 - 100.0",
        },
    }

    return {
        "risk_score": final_score,
        "risk_level": risk_level,
        "score_breakdown": breakdown,
        "recommendations": recommendations,
        "report_summary": summary,
    }
