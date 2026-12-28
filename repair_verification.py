"""Conservative, explainable before/after image comparison.

Image metrics describe visible image changes; they do not prove a repair is safe.
Human administrator approval remains mandatory.
"""
from __future__ import annotations

from pathlib import Path
import uuid

from PIL import Image, ImageOps


def _read_rgb(path):
    with Image.open(path) as source:
        return ImageOps.exif_transpose(source).convert("RGB")


def compare_repair(before_path, after_path, category, roi_box=None):
    requires_physical = category in {"Plumbing", "Electricity"}
    report = {"outcome": "PHYSICAL INSPECTION REQUIRED" if requires_physical else "VERIFICATION INCONCLUSIVE", "aligned": False,
              "before_size": None, "after_size": None, "matched_features": 0,
              "alignment_inliers": 0, "ssim": None, "changed_pixel_ratio": None,
              "edge_iou": None, "analysis_region": "whole aligned image", "roi_box_xyxy": None,
              "aligned_after_path": None, "difference_path": None,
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
        aligned_rgb = cv2.warpPerspective(np.asarray(after_pil), transform,
                                           (before.shape[1], before.shape[0]))
        valid = cv2.warpPerspective(np.ones_like(after, dtype=np.uint8), transform,
                                    (before.shape[1], before.shape[0])) > 0
        if int(valid.sum()) < int(before.size * 0.2):
            report["reason"] = "The aligned photographs share too little visible area; warden review is required."
            return report
        analysis_mask = valid.copy()
        if isinstance(roi_box, (list, tuple)) and len(roi_box) == 4:
            try:
                x1, y1, x2, y2 = [int(round(float(value))) for value in roi_box]
                x1, x2 = max(0, min(before.shape[1], x1)), max(0, min(before.shape[1], x2))
                y1, y2 = max(0, min(before.shape[0], y1)), max(0, min(before.shape[0], y2))
                roi_mask = np.zeros_like(valid, dtype=bool)
                if x2 > x1 and y2 > y1:
                    roi_mask[y1:y2, x1:x2] = True
                    roi_mask &= valid
                    if int(roi_mask.sum()) >= max(64, int(before.size * 0.005)):
                        analysis_mask = roi_mask
                        report["analysis_region"] = "model-proposed defect bounding box"
                        report["roi_box_xyxy"] = [x1, y1, x2, y2]
            except (TypeError, ValueError, OverflowError):
                pass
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
        report["ssim"] = round(float(np.mean(ssim_map[analysis_mask])), 4)
        changed = cv2.absdiff(before, aligned)
        report["changed_pixel_ratio"] = round(float(np.mean(changed[analysis_mask] >= 30)), 4)
        before_edges = cv2.Canny(before, 50, 150) > 0
        after_edges = cv2.Canny(aligned, 50, 150) > 0
        edge_union = np.count_nonzero((before_edges | after_edges) & analysis_mask)
        if edge_union:
            edge_intersection = np.count_nonzero(before_edges & after_edges & analysis_mask)
            report["edge_iou"] = round(float(edge_intersection / edge_union), 4)
        report["aligned"] = True
        changed[~analysis_mask] = 0
        heatmap = cv2.cvtColor(cv2.applyColorMap(changed, cv2.COLORMAP_INFERNO), cv2.COLOR_BGR2RGB)
        heatmap[~analysis_mask] = 0
        overlay = cv2.addWeighted(aligned_rgb, 0.55, heatmap, 0.45, 0)
        if report["roi_box_xyxy"]:
            x1, y1, x2, y2 = report["roi_box_xyxy"]
            cv2.rectangle(overlay, (x1, y1), (max(x1, x2 - 1), max(y1, y2 - 1)), (255, 220, 40), 2)
        aligned_name = f"repair-aligned-{uuid.uuid4().hex}.jpg"
        difference_name = f"repair-diff-{uuid.uuid4().hex}.jpg"
        output_dir = Path(after_path).parent
        Image.fromarray(aligned_rgb).save(output_dir / aligned_name, format="JPEG", quality=90)
        Image.fromarray(overlay).save(output_dir / difference_name, format="JPEG", quality=90)
        report["aligned_after_path"] = f"uploads/{aligned_name}"
        report["difference_path"] = f"uploads/{difference_name}"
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
