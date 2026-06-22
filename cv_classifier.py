"""
╔══════════════════════════════════════════════════════════════════╗
║          cv_classifier.py — Computer Vision Classification       ║
║          Core recycle sorting logic (Python side)                ║
╚══════════════════════════════════════════════════════════════════╝

This module defines the classification engine that maps
COCO-SSD detected object labels → recycle waste categories.

Key design decisions:
  1. EXCLUDED_OBJECTS: persons & animals NEVER classified as waste
  2. Confidence threshold: only predictions > MIN_CONFIDENCE are used
  3. Keyword matching: partial label matching for robustness
  4. Default fallback: unrecognized objects → General Waste
"""

from dataclasses import dataclass, field
from typing import Optional


# ════════════════════════════════════════════════════════════════════
#  DATA STRUCTURES
# ════════════════════════════════════════════════════════════════════

@dataclass
class WasteCategory:
    """Represents a single waste disposal category."""
    key:         str
    label:       str
    bin_name:    str
    bin_color:   str
    emoji:       str
    voice_text:  str
    objects:     list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "key":        self.key,
            "label":      self.label,
            "bin":        self.bin_name,
            "color":      self.bin_color,
            "emoji":      self.emoji,
            "voice":      self.voice_text,
            "objects":    self.objects
        }


@dataclass
class DetectionResult:
    """Result from classifying a single detected object."""
    raw_label:    str
    category:     Optional[WasteCategory]
    confidence:   float          # 0.0 – 1.0
    excluded:     bool = False
    exclude_reason: str = ""

    @property
    def is_valid(self) -> bool:
        """True if this detection should trigger an action."""
        return not self.excluded and self.category is not None

    def to_dict(self) -> dict:
        return {
            "raw_label":  self.raw_label,
            "category":   self.category.to_dict() if self.category else None,
            "confidence": round(self.confidence * 100, 1),
            "excluded":   self.excluded,
            "reason":     self.exclude_reason
        }


# ════════════════════════════════════════════════════════════════════
#  CLASSIFICATION ENGINE
# ════════════════════════════════════════════════════════════════════

# Minimum confidence score to accept a detection (40%)
MIN_CONFIDENCE = 0.40

# Objects that are NEVER classified as waste
# This prevents "person" from being flagged as General Waste
EXCLUDED_LABELS = frozenset([
    "person", "people", "man", "woman", "child", "boy", "girl",
    "face", "hand",
    "cat", "dog", "bird", "horse", "sheep", "cow",
    "elephant", "bear", "zebra", "giraffe",
    "fish", "rabbit", "hamster"
])

# Category definitions
CATEGORIES: list[WasteCategory] = [

    WasteCategory(
        key        = "plastic",
        label      = "Plastic",
        bin_name   = "Blue Bin",
        bin_color  = "#2979ff",
        emoji      = "🔵",
        voice_text = "This is plastic! Throw it in the blue bin.",
        objects    = [
            "bottle", "water bottle", "plastic bottle",
            "cup", "plastic cup",
            "wine glass", "goblet",
            "vase",
            "container", "plastic bag",
        ]
    ),

    WasteCategory(
        key        = "metal",
        label      = "Metal",
        bin_name   = "Grey Bin",
        bin_color  = "#90a4ae",
        emoji      = "⚫",
        voice_text = "This is metal! Throw it in the grey bin.",
        objects    = [
            "scissors", "shears",
            "fork", "spoon", "knife",
            "tin can", "can", "aluminum can",
            "wrench", "hammer",
            "key",
        ]
    ),

    WasteCategory(
        key        = "ewaste",
        label      = "E-Waste",
        bin_name   = "Orange Bin",
        bin_color  = "#ff6d00",
        emoji      = "🟠",
        voice_text = "This is electronic waste! Throw it in the orange bin.",
        objects    = [
            "cell phone", "mobile phone", "smartphone",
            "laptop", "notebook",
            "keyboard", "mouse",
            "remote", "remote control",
            "tv", "television", "monitor", "screen",
            "microwave", "oven",
            "toaster",
            "hair drier", "hair dryer", "blow dryer",
            "clock", "alarm clock",
            "refrigerator", "fridge",
            "blender",
            "printer", "scanner",
            "tablet", "ipad",
            "headphones", "earphones",
            "battery", "charger",
        ]
    ),

    WasteCategory(
        key        = "paper",
        label      = "Paper",
        bin_name   = "Yellow Bin",
        bin_color  = "#ffca28",
        emoji      = "🟡",
        voice_text = "This is paper! Throw it in the yellow bin.",
        objects    = [
            "book", "textbook", "novel",
            "paper bag", "bag",
            "magazine", "newspaper",
            "envelope",
            "cardboard", "box",
            "notebook", "notepad",
        ]
    ),

    WasteCategory(
        key        = "general",
        label      = "General Waste",
        bin_name   = "Green Bin",
        bin_color  = "#78909c",
        emoji      = "🟢",
        voice_text = "This is general waste! Throw it in the green bin.",
        objects    = [
            "teddy bear", "stuffed animal",
            "sports ball", "ball",
            "chair",
            "couch", "sofa",
            "umbrella",
            "handbag", "purse",
            "backpack",
            "suitcase",
            "shoe", "boot",
            "hat", "cap",
            "glasses", "sunglasses",
            "toothbrush",
            "toilet",
            "sink",
        ]
    ),
]

# Build reverse lookup: object_label → WasteCategory
_LOOKUP: dict[str, WasteCategory] = {}
for _cat in CATEGORIES:
    for _obj in _cat.objects:
        _LOOKUP[_obj.lower()] = _cat


# ════════════════════════════════════════════════════════════════════
#  PUBLIC INTERFACE
# ════════════════════════════════════════════════════════════════════

def classify(label: str, confidence: float = 1.0) -> DetectionResult:
    """
    Classify a COCO-SSD detected label into a waste category.

    Parameters
    ----------
    label      : str   — object class from COCO-SSD (e.g. "bottle")
    confidence : float — detection score from 0.0 to 1.0

    Returns
    -------
    DetectionResult with category info or exclusion reason
    """
    clean = label.lower().strip()

    # 1. Check confidence threshold
    if confidence < MIN_CONFIDENCE:
        return DetectionResult(
            raw_label=label, category=None,
            confidence=confidence, excluded=True,
            exclude_reason=f"confidence {confidence:.0%} below threshold {MIN_CONFIDENCE:.0%}"
        )

    # 2. Filter out living beings — NEVER classify as waste
    #    Only exclude if the label exactly matches an excluded word,
    #    OR starts with it (e.g. "person with bag"), but NOT compound
    #    nouns like "teddy bear" (bear is part of the toy name)
    SAFE_COMPOUNDS = {"teddy bear", "bear claw", "bear skin"}
    def _is_living(s):
        if s in SAFE_COMPOUNDS:
            return False           # explicitly allowed compound
        if s in EXCLUDED_LABELS:
            return True
        # check if label is "excluded_word + extra" not "extra + excluded_word"
        for ex in EXCLUDED_LABELS:
            if s == ex:
                return True
            if s.startswith(ex + " ") or s.endswith(" " + ex):
                # only flag if the whole token is the animal/person
                # e.g. "person walking" yes, "teddy bear" no (bear not at start)
                if s.startswith(ex):
                    return True
        return False
    if _is_living(clean):
        return DetectionResult(
            raw_label=label, category=None,
            confidence=confidence, excluded=True,
            exclude_reason="living being — not waste"
        )

    # 3. Exact match
    if clean in _LOOKUP:
        return DetectionResult(
            raw_label=label,
            category=_LOOKUP[clean],
            confidence=confidence
        )

    # 4. Partial / keyword match
    for obj_key, cat in _LOOKUP.items():
        if obj_key in clean or clean in obj_key:
            return DetectionResult(
                raw_label=label,
                category=cat,
                confidence=confidence
            )

    # 5. Default → General Waste
    general = next(c for c in CATEGORIES if c.key == "general")
    return DetectionResult(
        raw_label=label,
        category=general,
        confidence=confidence
    )


def classify_batch(detections: list[dict]) -> list[DetectionResult]:
    """
    Classify a list of detections.

    Parameters
    ----------
    detections : list of {"label": str, "confidence": float}

    Returns sorted list (best confidence first), persons filtered out.
    """
    results = [
        classify(d.get("label", ""), d.get("confidence", 1.0))
        for d in detections
    ]
    # Sort by confidence desc, put valid ones first
    results.sort(key=lambda r: (r.is_valid, r.confidence), reverse=True)
    return results


def get_best(detections: list[dict]) -> Optional[DetectionResult]:
    """Return the single best valid (non-excluded) detection."""
    results = classify_batch(detections)
    for r in results:
        if r.is_valid:
            return r
    return None


def print_rules_table():
    """Print a formatted table of all classification rules (for debug/demo)."""
    print("\n" + "═" * 60)
    print("  RECYCLE SORTING — Classification Rules")
    print("═" * 60)
    for cat in CATEGORIES:
        print(f"\n  {cat.emoji}  {cat.label.upper()} → {cat.bin_name}")
        print(f"     Objects: {', '.join(cat.objects[:6])}{'...' if len(cat.objects) > 6 else ''}")
    print(f"\n  🚫 Excluded (never classified): {', '.join(list(EXCLUDED_LABELS)[:8])}...")
    print("═" * 60 + "\n")


# ── Quick self-test ───────────────────────────────────────────────
if __name__ == "__main__":
    print_rules_table()

    test_cases = [
        ("bottle",     0.92),
        ("cell phone", 0.87),
        ("book",       0.78),
        ("scissors",   0.91),
        ("person",     0.99),   # ← must be excluded!
        ("cat",        0.85),   # ← must be excluded!
        ("laptop",     0.94),
        ("unknown",    0.30),   # ← below threshold
        ("teddy bear", 0.72),
    ]

    print("  CLASSIFICATION TEST RESULTS:")
    print("  " + "─" * 56)
    for label, conf in test_cases:
        result = classify(label, conf)
        if result.excluded:
            print(f"  🚫  {label:<15} ({conf:.0%})  →  EXCLUDED: {result.exclude_reason}")
        else:
            cat = result.category
            print(f"  {cat.emoji}  {label:<15} ({conf:.0%})  →  {cat.label:<14} [{cat.bin_name}]")
    print()