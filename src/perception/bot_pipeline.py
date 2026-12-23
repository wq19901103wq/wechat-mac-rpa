"""Overlap the Bot's two reads of a single changed frame."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import numpy as np
from PIL import Image
from scipy import ndimage

from src.layout.layout_parser import LayoutParser
from src.perception.smart_pipeline import SmartPerceptionPipeline
from src.utils.chat_utils import _chat_name_key, _chat_names_match


class BotLayoutParser(LayoutParser):
    def _parse_chat_list(self, left_elements, image_path=""):
        # Keep OCR numbers. A colour-only badge must be a small component,
        # including the part outside the avatar's top-right corner.
        rows = super()._parse_chat_list(left_elements)
        if not rows or not image_path:
            return rows
        sx, sy = self._scale_x, self._scale_y
        with Image.open(image_path) as image:
            strip = image.crop((0, 0, self._scaled_left_boundary, image.height))
            r, g, b = np.asarray(strip.convert("RGB"), dtype=np.int16).transpose(2, 0, 1)
        labels, _ = ndimage.label((r > 200) & (r - g > 50) & (r - b > 50))
        regions = ndimage.find_objects(labels)
        for row in rows:
            if row.unread_count:
                continue
            x, y = row.rect.x, row.rect.y
            corner = labels[max(0, y - int(15 * sy)):y + int(10 * sy), max(0, x - int(25 * sx)):x]
            for label, pixels in zip(*np.unique(corner, return_counts=True)):
                if label and pixels >= 50:
                    ys, xs = regions[label - 1]
                    if xs.stop - xs.start <= 35 * sx and ys.stop - ys.start <= 30 * sy:
                        row.unread_count = "1"
                        break
        return rows


class BotPerceptionPipeline(SmartPerceptionPipeline):
    _pending_api = None

    def __init__(self, profile, **kwargs):
        super().__init__(profile, **kwargs)
        self.layout = BotLayoutParser(profile)

    def _merge_chat_list(self, local_chat_list, api_chat_list, window_rect=None):
        # Only a unique match in both directions may update a clickable row.
        rows = sorted(local_chat_list, key=lambda item: item.rect.y)
        remaining = set(range(len(rows)))
        names = {i: item.get("nickname") or "" for i, item in enumerate(api_chat_list)}
        for match in (lambda a, b: _chat_name_key(a) == _chat_name_key(b), _chat_names_match):
            candidates = {i: [j for j, name in names.items() if name and match(rows[i].nickname, name)]
                          for i in remaining}
            for i, choices in candidates.items():
                if len(choices) != 1 or sum(choices[0] in group for group in candidates.values()) != 1:
                    continue
                j = choices[0]
                rows[i] = replace(rows[i], nickname=names.pop(j),
                                  unread_count=api_chat_list[j].get("unread_count") or rows[i].unread_count)
                remaining.remove(i)
        return rows

    def perceive(self):
        self._failed_read = False
        result = super().perceive()
        return None if self._failed_read else result

    def _run_with_api(self, image_path, window_rect, scale_factor):
        with ThreadPoolExecutor(max_workers=1) as pool:
            self._pending_api = (image_path, pool.submit(super()._run_api_pipeline, image_path))
            try:
                frame = super()._run_with_api(image_path, window_rect, scale_factor)
                self._failed_read = frame is None
                return frame
            finally:
                self._pending_api = None

    def _run_api_pipeline(self, image_path):
        if self._pending_api is None:
            return super()._run_api_pipeline(image_path)
        path, result = self._pending_api
        if path != image_path:
            raise ValueError("云端识别和本地布局的截图不一致")
        return result.result()
