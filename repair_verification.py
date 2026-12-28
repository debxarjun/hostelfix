"""Conservative, explainable before/after image comparison.

Image metrics describe visible image changes; they do not prove a repair is safe.
Human administrator approval remains mandatory.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps


def _read_rgb(path):
    with Image.open(path) as source:
        return ImageOps.exif_transpose(source).convert("RGB")


def compare_repair(before_path, after_path, category):
    requires_physical = category in {"Plumbing", "Electricity"}
    report = {"outcome": "PHYSICAL INSPECTION REQUIRED" if requires_physical else "VERIFICATION INCONCLUSIVE", "aligned": False,
              "before_size": None, "after_size": None, "matched_features": 0,
              "alignment_inliers": 0, "ssim": None, "changed_pixel_ratio": None,
              "before_quality": None, "after_quality": None,
              "physical_check_required": requires_physical,
              "reason": "A human administrator must review the evidence."}
    try:
        import cv2
        import numpy as np
        before_pil, after_pil = _read_rgb(before_path), _read_rgb(after_path)
        report["before_size"] = list(before_pil.size)
        report["after_size"] = list(after_pil.size)
        before = cv2.cvtColor(np.asarray(before_pil), cv2.COLOR_RGB2GRAY)
        after = cv2.cvtColor(np.asarray(after_pil), cv2.COLOR_RGB2GRAY)
        report["before_quality"] = {
            "mean_gray_0_255": round(float(np.mean(before)), 2),
            "laplacian_variance": round(float(cv2.Laplacian(before, cv2.CV_64F).var()), 2),
        }
        report["after_quality"] = {
            "mean_gray_0_255": round(float(np.mean(after)), 2),
            "laplacian_variance": round(float(cv2.Laplacian(after, cv2.CV_64F).var()), 2),
        }
        orb = cv2.ORB_create(nfeatures=1600)
        key_before, desc_before = orb.detectAndCompute(before, None)
        key_after, desc_after = orb.detectAndCompute(after, None)
        if desc_before is None or desc_after is None or len(key_before) < 8 or len(key_after) < 8:
            report["reason"] = "Too few stable visual features were found to align the photographs; warden review is required."
            return report
        pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(desc_after, desc_before, k=2)
        matches = [a for a, b in pairs if a.distance < 0.75 * b.distance]
        report["matched_features"] = len(matches)
        if len(matches) < 8:
            report["reason"] = "The photographs do not share enough matching visual features for a reliable comparison; warden review is required."
            return report
        src = np.float32([key_after[m.queryIdx].pt for m in matches]).reshape(-1, 1, 2)
        dst = np.float32([key_before[m.trainIdx].pt for m in matches]).reshape(-1, 1, 2)
        transform, mask = cv2.findHomography(src, dst, cv2.RANSAC, 4.0)
        inliers = int(mask.sum()) if mask is not None else 0
        report["alignment_inliers"] = inliers
        if transform is None or inliers < 8:
            report["reason"] = "Perspective alignment was not stable enough to compare the affected area; warden review is required."
            return report
        aligned = cv2.warpPerspective(after, transform, (before.shape[1], before.shape[0]))
        valid = cv2.warpPerspective(np.ones_like(after, dtype=np.uint8), transform,
                                    (before.shape[1], before.shape[0])) > 0
        if int(valid.sum()) < int(before.size * 0.2):
            report["reason"] = "The aligned photographs share too little visible area; warden review is required."
            return report
        # SSIM is calculated explicitly. The thresholded difference ratio uses an
        # absolute grayscale delta of 30/255 and is only a descriptive image metric.
        # Quality figures are Laplacian variance and mean grayscale; no universal
        # pass/fail thresholds are used because capture conditions vary by site.
        x, y = before.astype(np.float64), aligned.astype(np.float64)
        mu_x = cv2.GaussianBlur(x, (11, 11), 1.5)
        mu_y = cv2.GaussianBlur(y, (11, 11), 1.5)
        sigma_x = cv2.GaussianBlur(x*x, (11, 11), 1.5) - mu_x*mu_x
        sigma_y = cv2.GaussianBlur(y*y, (11, 11), 1.5) - mu_y*mu_y
        sigma_xy = cv2.GaussianBlur(x*y, (11, 11), 1.5) - mu_x*mu_y
        ssim_map = ((2*mu_x*mu_y + 6.5025) * (2*sigma_xy + 58.5225)) / ((mu_x*mu_x + mu_y*mu_y + 6.5025) * (sigma_x + sigma_y + 58.5225))
        report["ssim"] = round(float(np.mean(ssim_map[valid])), 4)
        report["changed_pixel_ratio"] = round(float(np.mean(np.abs(x[valid]-y[valid]) >= 30)), 4)
        report["aligned"] = True
        if report["physical_check_required"]:
            report["outcome"] = "PHYSICAL INSPECTION REQUIRED"
            report["reason"] = ("Photographs align and image-change metrics were recorded, but they cannot establish that a water leak stopped or an electrical fitting is safe. "
                                "A warden must record a physical inspection before approval.")
        else:
            report["reason"] = ("Photographs align. Structural similarity and changed-pixel ratio are descriptive and are not validated repair scores; "
                                "the warden must inspect the before/after evidence and decide.")
        return report
    except Exception as error:
        report["reason"] = f"Image comparison was unavailable ({type(error).__name__}); a manual review is required."
        return report

