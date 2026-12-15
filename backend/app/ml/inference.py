
"""ML Inference Engine for Clinical Triage Acuity Assessment."""
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
from typing import Dict, List, Optional

import joblib
import numpy as np
import pandas as pd

from app.schemas.ml import (
    AcuityProbability,
    ModelEvaluationResponse,
    ModelEvaluationSummary,
    ModelStatusResponse,
    TriagePredictionRequest,
    TriagePredictionResponse,
)
from app.services.emergency_screening import run_emergency_screening


logger = logging.getLogger("medqueue.ml.inference")

# Operational review triggers only; NOT clinical thresholds or a validated triage policy.
LOW_CONFIDENCE_REVIEW_THRESHOLD = 0.60
LOW_PROBABILITY_MARGIN_REVIEW_THRESHOLD = 0.15
MISSING_VITALS_REVIEW_COUNT = 3


ACUITY_LABELS = {
    1: "Acuity 1: Critical / Immediate Resuscitation",
    2: "Acuity 2: Emergency",
    3: "Acuity 3: Urgent",
    4: "Acuity 4: Less Urgent",
    5: "Acuity 5: Non-Urgent",
}

ACUITY_TIERS = {
    1: "HIGH",
    2: "HIGH",
    3: "MEDIUM",
    4: "LOW",
    5: "LOW",
}


class TriageMLPredictor:
    """Inference service maintaining cached trained models and metadata."""

    def __init__(self):
        backend_root = Path(__file__).resolve().parent.parent.parent
        self.models_dir = backend_root / "models"
        self.reports_dir = backend_root / "reports"
        self._loaded_models: Dict[str, any] = {}
        self._metadata: Optional[Dict[str, any]] = None

    def get_metadata(self) -> Dict[str, any]:
        """Load or return cached pipeline metadata."""
        if self._metadata is None:
            meta_file = self.models_dir / "pipeline_metadata.json"

            if meta_file.exists():
                with open(meta_file, "r") as f:
                    self._metadata = json.load(f)
            else:
                self._metadata = {}

        return self._metadata

    def list_available_models(self) -> List[str]:
        """Return list of serialized joblib model files available."""
        if not self.models_dir.exists():
            return []

        files = list(self.models_dir.glob("*.joblib"))

        return [
            f.stem
            for f in sorted(files)
            if f.stem != "champion_model"
        ]

    def load_model(self, model_identifier: str = "model_b_xgboost"):
        """Load pipeline from cache or disk."""
        clean_name = model_identifier.replace(".joblib", "")

        if clean_name in self._loaded_models:
            return self._loaded_models[clean_name]

        model_path = self.models_dir / f"{clean_name}.joblib"

        if not model_path.exists():
            # Try champion fallback.
            champ_path = self.models_dir / "champion_model.joblib"

            if champ_path.exists():
                logger.warning(
                    "Model '%s' not found. Falling back to champion_model.",
                    clean_name,
                )
                model_path = champ_path
                clean_name = "champion_model"
            else:
                raise FileNotFoundError(
                    f"Trained model '{clean_name}' not found at {model_path}"
                )

        logger.info("Loading ML pipeline: %s", model_path)

        pipeline = joblib.load(model_path)
        self._loaded_models[clean_name] = pipeline

        return pipeline

    def get_status(self) -> ModelStatusResponse:
        """Get model inventory and training status."""
        available = self.list_available_models()
        meta = self.get_metadata()

        is_trained = (
            len(available) > 0
            and (self.models_dir / "champion_model.joblib").exists()
        )

        return ModelStatusResponse(
            is_trained=is_trained,
            available_models=available,
            default_model=(
                "model_b_xgboost"
                if "model_b_xgboost" in available
                else (available[0] if available else "none")
            ),
            trained_at=meta.get("trained_at"),
            dataset_records=(
                meta.get("train_samples", 0)
                + meta.get("val_samples", 0)
            ),
            features_count={
                "model_a_features": len(meta.get("features_a", [])),
                "model_b_features": len(meta.get("features_b", [])),
            },
            models_dir=str(self.models_dir),
        )

    def get_evaluation_report(self) -> Optional[ModelEvaluationResponse]:
        """Load and return evaluation report."""
        report_file = self.reports_dir / "model_evaluation_report.json"

        if not report_file.exists():
            return None

        with open(report_file, "r") as f:
            data = json.load(f)

        models_list = [
            ModelEvaluationSummary(
                model_name=m["model_name"],
                model_family=m["model_family"],
                feature_set=m["feature_set"],
                macro_f1=m["macro_f1"],
                balanced_accuracy=m["balanced_accuracy"],
                accuracy=m["accuracy"],
                per_class_f1=m["per_class_f1"],
                confusion_matrix=m["confusion_matrix"],
            )
            for m in data.get("models", [])
        ]

        return ModelEvaluationResponse(
            trained_at=data.get("generated_at", ""),
            train_samples=data.get("train_samples", 0),
            val_samples=data.get("val_samples", 0),
            models=models_list,
            champion_model=data.get(
                "champion_model",
                "model_b_xgboost",
            ),
            target_leakage_safeguards=data.get(
                "target_leakage_safeguards",
                [],
            ),
        )

    @staticmethod
    def _map_model_classes_to_acuity(classes_in_model: List[int]) -> Dict[int, int]:
        """
        Normalize model class labels to the application's acuity scale.

        XGBoost training uses zero-based labels:
            0, 1, 2, 3, 4

        Other model families use one-based labels:
            1, 2, 3, 4, 5

        The API always exposes acuity levels 1 through 5.
        """
        zero_based_classes = {0, 1, 2, 3, 4}
        one_based_classes = {1, 2, 3, 4, 5}

        if len(classes_in_model) != len(set(classes_in_model)):
            raise ValueError(
                f"Duplicate model class labels: {classes_in_model}"
            )

        actual_classes = set(classes_in_model)

        if actual_classes == zero_based_classes:
            return {
                class_id: class_id + 1
                for class_id in classes_in_model
            }

        if actual_classes == one_based_classes:
            return {
                class_id: class_id
                for class_id in classes_in_model
            }

        raise ValueError(
            f"Unsupported model class labels: {classes_in_model}. "
            "Expected zero-based 0..4 or one-based 1..5."
        )

    def predict(self, req: TriagePredictionRequest) -> TriagePredictionResponse:
        """Run ML inference for a patient clinical payload."""
        selected_model_name = (
            req.model_type or "model_b_xgboost"
        )

        pipeline = self.load_model(selected_model_name)
        meta = self.get_metadata()

        is_model_b = (
            "model_b" in selected_model_name.lower()
            or selected_model_name == "champion_model"
        )

        expected_features = meta.get(
            "features_b" if is_model_b else "features_a",
            [],
        )

        # ---------------------------------------------------------
        # 0. Independent Emergency Screening Layer (Pre-ML Safety)
        # ---------------------------------------------------------
        temp_f = (
            req.temperature_c * 9.0 / 5.0 + 32.0
            if req.temperature_c is not None
            else None
        )

        emergency_eval = run_emergency_screening(
            vitals={
                "spo2": req.spo2,
                "systolic_bp": req.systolic_bp,
                "diastolic_bp": req.diastolic_bp,
                "heart_rate": req.heart_rate,
                "respiratory_rate": req.respiratory_rate,
                "temperature": temp_f,
            },
            symptoms=[],
            chief_complaint=req.chief_complaint_system,
            mental_status=req.mental_status_triage,
        )

        # ---------------------------------------------------------
        # 1. Identify missing vitals
        # ---------------------------------------------------------
        missing_vitals: List[str] = []

        vital_checks = [
            ("systolic_bp", req.systolic_bp),
            ("diastolic_bp", req.diastolic_bp),
            ("heart_rate", req.heart_rate),
            ("respiratory_rate", req.respiratory_rate),
            ("temperature_c", req.temperature_c),
            ("spo2", req.spo2),
            ("gcs_total", req.gcs_total),
            ("pain_score", req.pain_score),
        ]

        for name, val in vital_checks:
            if val is None:
                missing_vitals.append(name)

        # ---------------------------------------------------------
        # 2. Derive physiological indices if missing
        # ---------------------------------------------------------
        sbp = req.systolic_bp
        dbp = req.diastolic_bp
        hr = req.heart_rate

        map_val = None
        pulse_press = None
        shock_idx = None

        if sbp is not None and dbp is not None:
            map_val = dbp + (sbp - dbp) / 3.0
            pulse_press = sbp - dbp

        if hr is not None and sbp is not None and sbp > 0:
            shock_idx = hr / sbp

        # NEWS2 approximation based on available components.
        # This is a feature-engineering approximation, not a validated
        # replacement for a complete clinical NEWS2 assessment.
        news2 = 0

        if req.spo2 is not None:
            if req.spo2 <= 91:
                news2 += 3
            elif req.spo2 <= 93:
                news2 += 2
            elif req.spo2 <= 95:
                news2 += 1

        if req.respiratory_rate is not None:
            if req.respiratory_rate <= 8 or req.respiratory_rate >= 25:
                news2 += 3
            elif req.respiratory_rate >= 21:
                news2 += 2
            elif req.respiratory_rate <= 11:
                news2 += 1

        if hr is not None:
            if hr <= 40 or hr >= 131:
                news2 += 3
            elif hr >= 111:
                news2 += 2
            elif hr <= 50 or hr >= 91:
                news2 += 1

        if sbp is not None:
            if sbp <= 90:
                news2 += 3
            elif sbp <= 100:
                news2 += 2
            elif sbp <= 110:
                news2 += 1

        # ---------------------------------------------------------
        # 3. Build single-row feature dictionary
        # ---------------------------------------------------------
        row_dict: Dict[str, any] = {
            "age": req.age,
            "sex": req.sex or "M",
            "arrival_mode": req.arrival_mode or "walk-in",
            "mental_status_triage": (
                req.mental_status_triage or "alert"
            ),
            "chief_complaint_system": (
                req.chief_complaint_system or "general"
            ),
            "systolic_bp": sbp,
            "diastolic_bp": dbp,
            "mean_arterial_pressure": map_val,
            "pulse_pressure": pulse_press,
            "heart_rate": hr,
            "respiratory_rate": req.respiratory_rate,
            "temperature_c": req.temperature_c,
            "spo2": req.spo2,
            "gcs_total": (
                req.gcs_total
                if req.gcs_total is not None
                else 15.0
            ),
            "pain_score": (
                req.pain_score
                if req.pain_score is not None
                else 0.0
            ),
            "shock_index": shock_idx,
            "news2_score": news2,
        }

        # Explicit missingness indicator features.
        for vname, _ in vital_checks:
            row_dict[f"{vname}_isna"] = (
                1.0 if vname in missing_vitals else 0.0
            )

        row_dict["shock_index_isna"] = (
            1.0 if shock_idx is None else 0.0
        )
        row_dict["mean_arterial_pressure_isna"] = (
            1.0 if map_val is None else 0.0
        )
        row_dict["pulse_pressure_isna"] = (
            1.0 if pulse_press is None else 0.0
        )

        # Medical History features for Model B.
        if is_model_b:
            row_dict["num_comorbidities"] = float(
                req.num_comorbidities or 0
            )
            row_dict["num_active_medications"] = float(
                req.num_active_medications or 0
            )
            row_dict["num_prior_ed_visits_12m"] = float(
                req.num_prior_ed_visits_12m or 0
            )
            row_dict["num_prior_admissions_12m"] = float(
                req.num_prior_admissions_12m or 0
            )

            # Map specific verified comorbidities.
            verified_comorbs = [
                c.lower().strip()
                for c in (req.comorbidities or [])
            ]

            comorb_keys = [
                "hx_hypertension",
                "hx_diabetes_type2",
                "hx_diabetes_type1",
                "hx_asthma",
                "hx_copd",
                "hx_heart_failure",
                "hx_atrial_fibrillation",
                "hx_ckd",
                "hx_liver_disease",
                "hx_malignancy",
                "hx_obesity",
                "hx_depression",
                "hx_anxiety",
                "hx_dementia",
                "hx_epilepsy",
                "hx_hypothyroidism",
                "hx_hyperthyroidism",
                "hx_hiv",
                "hx_coagulopathy",
                "hx_immunosuppressed",
                "hx_pregnant",
                "hx_substance_use_disorder",
                "hx_coronary_artery_disease",
                "hx_stroke_prior",
                "hx_peripheral_vascular_disease",
            ]

            for ck in comorb_keys:
                clean_term = ck.replace("hx_", "").replace("_", " ")

                row_dict[ck] = (
                    1.0
                    if any(
                        clean_term in vc or vc in clean_term
                        for vc in verified_comorbs
                    )
                    else 0.0
                )

        # Create DataFrame.
        feature_df = pd.DataFrame([row_dict])

        # If expected features are known from metadata, ensure all exist.
        if expected_features:
            for col in expected_features:
                if col not in feature_df.columns:
                    feature_df[col] = (
                        np.nan
                        if not col.endswith("_isna")
                        else 0.0
                    )

            feature_df = feature_df[expected_features]

        
        # ---------------------------------------------------------
        # 4. Execute prediction and normalize model class labels
        # ---------------------------------------------------------
        if not hasattr(pipeline, "classes_"):
            raise ValueError(
                "Loaded model does not expose class labels."
            )

        predicted_class = int(pipeline.predict(feature_df)[0])
        probabilities_raw = np.asarray(
            pipeline.predict_proba(feature_df)[0],
            dtype=float,
        )

        classes_in_model = [
            int(cls_id) for cls_id in pipeline.classes_
        ]

        if len(probabilities_raw) != len(classes_in_model):
            raise ValueError(
                "Model probability output does not match its class labels."
            )

        class_to_acuity = self._map_model_classes_to_acuity(
            classes_in_model
        )

        if predicted_class not in class_to_acuity:
            raise ValueError(
                f"Predicted class {predicted_class} is not present "
                f"in model classes {classes_in_model}."
            )

        # Convert raw model class into standard acuity level 1..5.
        predicted_acuity = class_to_acuity[predicted_class]

        # Validate model probabilities.
        if (
            not np.all(np.isfinite(probabilities_raw))
            or np.any(probabilities_raw < 0.0)
        ):
            raise ValueError(
                "Model returned invalid probability values."
            )

        probability_total = float(np.sum(probabilities_raw))

        if probability_total <= 0.0:
            raise ValueError(
                "Model returned an invalid probability distribution."
            )

        # Map probability columns using the model's actual class ordering.
        prob_map: Dict[int, float] = {
            level: 0.0 for level in range(1, 6)
        }

        for idx, cls_id in enumerate(classes_in_model):
            acuity_level = class_to_acuity[cls_id]
            prob_map[acuity_level] = float(
                probabilities_raw[idx] / probability_total
            )

        probabilities_list = [
            AcuityProbability(
                acuity_level=level,
                level_name=ACUITY_LABELS[level],
                probability=round(prob_map[level], 4),
            )
            for level in range(1, 6)
        ]

        # Model confidence is based on the original model prediction.
        # It is not recalculated after an independent emergency override.
        confidence = round(
            prob_map[predicted_acuity],
            4,
        )

        sorted_probs = sorted(
            prob_map.values(),
            reverse=True,
        )

        probability_margin = (
            sorted_probs[0] - sorted_probs[1]
            if len(sorted_probs) >= 2
            else 0.0
        )

        # Operational review triggers.
        review_reasons: List[str] = []

        if confidence < LOW_CONFIDENCE_REVIEW_THRESHOLD:
            review_reasons.append(
                "LOW_MODEL_CONFIDENCE: prediction requires clinician review"
            )

        if probability_margin < LOW_PROBABILITY_MARGIN_REVIEW_THRESHOLD:
            review_reasons.append(
                "CLOSE_CLASS_PROBABILITIES: model classes are insufficiently separated"
            )

        if len(missing_vitals) >= MISSING_VITALS_REVIEW_COUNT:
            review_reasons.append(
                "MULTIPLE_MISSING_VITALS: review assessment completeness"
            )

        if predicted_acuity <= 2:
            review_reasons.append(
                "HIGH_URGENCY_PREDICTION: clinician assessment and confirmation required"
            )

        # Preserve the original ML prediction separately from the final
        # safety-adjusted acuity. Emergency status is determined ONLY by the
        # independent emergency-screening layer, not by acuity class alone.
        model_predicted_acuity = predicted_acuity
        final_acuity = model_predicted_acuity
        emergency_reasons = list(emergency_eval.escalation_reasons or [])

        if emergency_eval.is_emergency:
            review_reasons.append(
                "EMERGENCY_SCREENING_TRIGGER: emergency pathway takes precedence over routine queue"
            )
            # Keep the original model prediction and its probabilities intact.
            # The independent safety layer escalates the final acuity to Level 1.
            final_acuity = 1

        severity = ACUITY_TIERS[final_acuity]
        is_emergency = bool(emergency_eval.is_emergency)
        urgency_tier = severity

        # ---------------------------------------------------------
        # 6. Extract contributing clinical factors
        # ---------------------------------------------------------
        factors: List[str] = []

        if emergency_eval.is_emergency:
            for reason in emergency_eval.escalation_reasons:
                factors.append(
                    f"EMERGENCY SAFETY OVERRIDE: {reason}"
                )

            factors.append(
                "CLINICAL GOVERNANCE: Emergency safety warning cannot "
                "be overridden by ML scoring or missing medical history. "
                "The qualified clinician remains responsible for all "
                "final clinical and triage decisions."
            )

        if req.spo2 is not None and req.spo2 < 92:
            factors.append(
                f"Hypoxia detected: SpO2 {req.spo2:.1f}%"
            )

        if sbp is not None and (
            sbp >= 180 or (dbp is not None and dbp >= 110)
        ):
            factors.append(
                f"Severe Hypertensive range: "
                f"{sbp:.0f}/{dbp or 0:.0f} mmHg"
            )

        if sbp is not None and sbp < 90:
            factors.append(
                f"Hypotension/Shock risk: SBP {sbp:.0f} mmHg"
            )

        if hr is not None and (hr > 125 or hr < 45):
            factors.append(
                f"Marked Dysrhythmia/Tachycardia: {hr:.0f} bpm"
            )

        if req.respiratory_rate is not None and (
            req.respiratory_rate > 30
            or req.respiratory_rate < 10
        ):
            factors.append(
                f"Critical Respiratory Variance: "
                f"{req.respiratory_rate:.0f} bpm"
            )

        if req.mental_status_triage in [
            "drowsy",
            "agitated",
            "unresponsive",
        ]:
            factors.append(
                f"Altered Mental Status: "
                f"'{req.mental_status_triage}'"
            )

        if req.age >= 75 or req.age <= 2:
            factors.append(
                f"Vulnerable Age Group: {req.age:.0f} yrs"
            )

        if is_model_b and (req.num_comorbidities or 0) >= 3:
            factors.append(
                f"Multiple Multimorbid Chronic Conditions "
                f"({req.num_comorbidities})"
            )

        if missing_vitals:
            factors.append(
                "Unobtainable/Missing Vitals at Intake: "
                f"{', '.join(missing_vitals)}"
            )

        if not factors:
            factors.append(
                "Vital signs and triage markers within standard "
                "outpatient tolerances"
            )


        # ---------------------------------------------------------
        # 7. Construct API response
        # ---------------------------------------------------------
        return TriagePredictionResponse(
            model_predicted_acuity=model_predicted_acuity,
            final_acuity=final_acuity,
            acuity_label=ACUITY_LABELS.get(
                final_acuity,
                f"Acuity {final_acuity}",
            ),
            severity=severity,
            is_emergency=is_emergency,
            emergency_reasons=emergency_reasons,
            review_required=bool(review_reasons),
            review_reasons=review_reasons,
            confidence=confidence,
            probabilities=probabilities_list,
            model_used=selected_model_name,
            missing_vitals_count=len(missing_vitals),
            missing_vitals=missing_vitals,
            contributing_factors=factors,
            # Compatibility aliases retained for existing clients/tests.
            predicted_acuity=final_acuity,
            urgency_tier=severity,
            created_at=datetime.now(timezone.utc),
        )


# Global singleton instance
predictor_instance = TriageMLPredictor()

def test_triage_predict_xgboost_class_mapping():
    """Verify XGBoost zero-based classes map to API acuity levels 1-5."""
    payload = {
        "age": 35,
        "sex": "M",
        "arrival_mode": "walk-in",
        "chief_complaint_system": "general",
        "mental_status_triage": "alert",
        "systolic_bp": 120.0,
        "diastolic_bp": 80.0,
        "heart_rate": 72.0,
        "respiratory_rate": 16.0,
        "temperature_c": 36.8,
        "spo2": 98.0,
        "gcs_total": 15.0,
        "pain_score": 2.0,
        "model_type": "model_b_xgboost",
    }

    resp = client.post("/api/v1/models/predict", json=payload)

    assert resp.status_code == 200
    result = resp.json()

    assert 1 <= result["model_predicted_acuity"] <= 5
    assert 1 <= result["final_acuity"] <= 5
    assert result["predicted_acuity"] == result["final_acuity"]
    assert result["severity"] in ["HIGH", "MEDIUM", "LOW"]
    assert result["urgency_tier"] == result["severity"]
    assert result["urgency_tier"] in ["HIGH", "MEDIUM", "LOW"]
    assert len(result["probabilities"]) == 5

    probability_sum = sum(
        item["probability"] for item in result["probabilities"]
    )
    assert 0.99 <= probability_sum <= 1.01

    assert sorted(
        item["acuity_level"] for item in result["probabilities"]
    ) == [1, 2, 3, 4, 5]