"""
ML Signal Scorer.

Loads trained LightGBM model and scores incoming signals.
Output: probability 0-1 that the signal will be profitable.
Only signals above the threshold get executed.
"""

import logging
import pickle
from pathlib import Path
from typing import TYPE_CHECKING

# Lazy imports (10/06/2026): pandas y features se importan DENTRO de los
# metodos que los usan. src/main.py instancia SignalScorer SIEMPRE (aunque
# ml.enabled sea false), asi que un import a nivel modulo cargaba pandas en
# el bot vivo del VPS — exactamente lo que el lazy-import del 29/05 en
# signals/funding_rate/__init__.py quiso evitar, pero por otra puerta.
# Con ML deshabilitado, score_signal nunca corre y pandas nunca se carga.
if TYPE_CHECKING:
    import pandas as pd

log = logging.getLogger("alpha_bot.ml.scorer")

MODELS_DIR = Path(__file__).parent.parent.parent / "models"
DEFAULT_MODEL = MODELS_DIR / "signal_scorer.pkl"


class SignalScorer:
    """Scores signal reliability using trained LightGBM model."""

    def __init__(self, model_path: Path | None = None, threshold: float = 0.55):
        self.model = None
        self.feature_names = None
        self.threshold = threshold
        self._model_path = model_path or DEFAULT_MODEL
        self._loaded = False

    def load(self) -> bool:
        """Load model from disk. Returns True if successful.

        Security: pickle.load executes arbitrary code during deserialization, so we
        only load from the project's own models/ directory. A .pkl dropped elsewhere
        (or a path traversal via a config value) is refused.
        """
        model_path = self._model_path.resolve()
        if MODELS_DIR.resolve() not in model_path.parents and model_path.parent != MODELS_DIR.resolve():
            log.error("Refusing to load model outside models/ directory: %s", model_path)
            return False
        if not model_path.exists():
            log.warning("No model found at %s", model_path)
            return False

        try:
            with open(model_path, "rb") as f:
                data = pickle.load(f)  # noqa: S301 — trusted path, see check above
            self.model = data["model"]
            self.feature_names = data["feature_names"]
            self._loaded = True
            log.info("Model loaded from %s (%d features)",
                     model_path, len(self.feature_names))
            return True
        except Exception as e:
            log.error("Failed to load model: %s", e)
            return False

    @property
    def is_ready(self) -> bool:
        return self._loaded and self.model is not None

    def score_signal(
        self,
        signal: dict,
        funding_df: "pd.DataFrame",
        candles_df: "pd.DataFrame",
        oi_df: "pd.DataFrame | None" = None,
    ) -> dict:
        """
        Score a single signal.

        Returns dict with:
            - score: float 0-1 (probability of profitable trade)
            - pass_threshold: bool (score >= threshold)
            - features: dict of computed features (for debugging)
        """
        if not self.is_ready:
            log.warning("Scorer not ready — passing signal through unscored")
            return {
                "score": None,
                "pass_threshold": True,  # Pass through if no model
                "features": {},
            }

        import pandas as pd
        from src.ml.features import build_features_for_signal

        features = build_features_for_signal(signal, funding_df, candles_df, oi_df)

        if features is None:
            log.debug("Could not build features for %s at %s",
                      signal.get("symbol"), signal.get("timestamp"))
            return {
                "score": None,
                "pass_threshold": False,
                "features": {},
            }

        # Align features with model's expected columns
        row = {}
        for fname in self.feature_names:
            row[fname] = features.get(fname, 0)

        X = pd.DataFrame([row])
        proba = self.model.predict_proba(X)[0, 1]

        result = {
            "score": round(float(proba), 4),
            "pass_threshold": proba >= self.threshold,
            "features": features,
        }

        log.info("Signal %s %s: score=%.3f threshold=%.2f -> %s",
                 signal.get("symbol"), signal.get("direction"),
                 proba, self.threshold,
                 "PASS" if result["pass_threshold"] else "REJECT")

        return result

    def score_batch(
        self,
        signals: list[dict],
        funding_df: "pd.DataFrame",
        candles_df: "pd.DataFrame",
        oi_df: "pd.DataFrame | None" = None,
    ) -> list[dict]:
        """Score multiple signals. Returns list of score results."""
        results = []
        for sig in signals:
            result = self.score_signal(sig, funding_df, candles_df, oi_df)
            result["signal"] = sig
            results.append(result)
        return results

    def filter_signals(
        self,
        signals: list[dict],
        funding_df: "pd.DataFrame",
        candles_df: "pd.DataFrame",
        oi_df: "pd.DataFrame | None" = None,
    ) -> list[dict]:
        """Score and filter signals, returning only those above threshold."""
        scored = self.score_batch(signals, funding_df, candles_df, oi_df)
        passed = [s for s in scored if s["pass_threshold"]]

        log.info("ML filter: %d/%d signals passed (threshold=%.2f)",
                 len(passed), len(signals), self.threshold)

        return passed
