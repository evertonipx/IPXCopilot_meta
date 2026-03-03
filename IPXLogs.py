import os
from datetime import datetime

class Logs:
    def __init__(self, base_log_dir='C:\\IPXCopilot\\Logs'):
        self.base_log_dir = base_log_dir
        self._create_log_directories()

    def _create_log_directories(self):
        for level in ["Process", "GetCarInfo", "GetFaceInfo", "System"]:
            path = os.path.join(self.base_log_dir, level)
            os.makedirs(path, exist_ok=True)

    def _get_log_file(self, level):
        date_str = datetime.now().strftime('%Y-%m-%d')
        return os.path.join(self.base_log_dir, level, f"{level}Logs-{date_str}.log")

    def log_with_level(self, level, message):
        safe_message = str(message).replace("\n", " ")
        try:
            log_file = self._get_log_file(level)
            with open(log_file, "a", encoding="utf-8", errors="replace") as file:
                file.write(f"[{datetime.now().strftime('%Y/%m/%d - %H:%M:%S')}]: {safe_message}\n")
        except Exception:
            self._create_log_directories()
            log_file = self._get_log_file(level)
            with open(log_file, "a", encoding="utf-8", errors="replace") as file:
                file.write(f"[{datetime.now().strftime('%Y/%m/%d - %H:%M:%S')}]: {safe_message}\n")

    def process(self, message):
        self.log_with_level('Process', message)

    def getcarinfo(self, message):
        self.log_with_level('GetCarInfo', message)

    def getfaceinfo(self, message):
        self.log_with_level('GetFaceInfo', message)

    def system(self, message):
        self.log_with_level('System', message)
