"""Overlap the Bot's two reads of a single changed frame."""

from concurrent.futures import ThreadPoolExecutor

from src.perception.smart_pipeline import SmartPerceptionPipeline


class BotPerceptionPipeline(SmartPerceptionPipeline):
    _pending_api = None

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
