class DegradationDetector:
    """
    流式输出退化检测器。

    检测三种重复退化模式：
    - Period 1: 单字符连续重复 (AAAA...)
    - Period 2: 双字符交替循环 (ABAB...)
    - Period 3: 三字符循环 (ABCABC...)

    灵感来源：LinguaGacha 的流式退化检测器。
    当前作为工具类提供，可在未来流式请求中用于提前中断退化的输出。
    """

    # 触发退化判定的重复次数阈值
    # 由 50 下调至 24：合法文本（如省略号、分隔线、连续叹号）极少连续重复达到该量级，
    # 但模型陷入死循环时能更早中断，减少无效流式输出与等待。
    THRESHOLD: int = 24

    # 原文重复放宽：2 倍是因为原文 2 字符单元（HA）可能译成 2 个单字（哈哈），
    # +16 给翻译扩写留余量。真正的死循环是几百上千字符，仍会中断。
    # 三个周期共用一个阈值（取原文三种周期里最长的那个）：原文「HA×30」是周期 2，
    # 译成「哈×30」是周期 1，按周期分别取阈值会漏掉这种转换。
    SOURCE_REPEAT_SCALE: int = 2
    SOURCE_REPEAT_MARGIN: int = 16

    def __init__(self, source_text: str | None = None) -> None:
        # 不带原文 / 空串 / 非 str 时阈值仍为 THRESHOLD，check_window 等旧调用行为不变。
        self._threshold: int = __class__.resolve_threshold(source_text)
        self.reset()

    def reset(self) -> None:
        self._last: str = ""
        self._second_last: str = ""
        self._third_last: str = ""
        self._period_1_run: int = 0
        self._period_2_run: int = 0
        self._period_3_run: int = 0
        self._degraded: bool = False

    @property
    def is_degraded(self) -> bool:
        return self._degraded

    def _advance(self, ch: str) -> None:
        """按与历史 feed 完全相同的规则推进一个非空白字符。"""
        # Period 1: 单字符连续重复
        if ch == self._last:
            self._period_1_run += 1
        else:
            self._period_1_run = 1

        # Period 2: AB 交替循环（当前字符 == 倒数第二个，且倒数第二个 != 倒数第一个）
        if (
            self._second_last != ""
            and ch == self._second_last
            and self._second_last != self._last
        ):
            self._period_2_run += 1
        else:
            self._period_2_run = 0

        # Period 3: ABC 循环（当前 == 倒数第三个，且三者互不相同）
        if (
            self._third_last != ""
            and ch == self._third_last
            and self._third_last != self._second_last
            and self._second_last != self._last
            and self._third_last != self._last
        ):
            self._period_3_run += 1
        else:
            self._period_3_run = 0

        # 滑动窗口
        self._third_last = self._second_last
        self._second_last = self._last
        self._last = ch

    def feed(self, text: str) -> bool:
        """
        逐字符喂入文本，检测退化。

        Args:
            text: 新增的流式输出文本片段。

        Returns:
            True 表示检测到退化，应中断输出。
        """
        if self._degraded:
            return True

        for ch in text:
            if ch.isspace():
                continue

            self._advance(ch)

            # 判定：使用随原文放宽后的阈值，而不是固定 THRESHOLD。
            if (
                self._period_1_run >= self._threshold
                or self._period_2_run >= self._threshold
                or self._period_3_run >= self._threshold
            ):
                self._degraded = True
                return True

        return False

    @classmethod
    def measure_runs(cls, text) -> tuple[int, int, int]:
        """用与 feed 相同的计数规则跑完整段文本，返回三种周期各自出现过的最长计数。"""
        if not isinstance(text, str):
            return (0, 0, 0)

        detector = cls()
        max_period_1 = 0
        max_period_2 = 0
        max_period_3 = 0
        for ch in text:
            if ch.isspace():
                continue
            detector._advance(ch)
            if detector._period_1_run > max_period_1:
                max_period_1 = detector._period_1_run
            if detector._period_2_run > max_period_2:
                max_period_2 = detector._period_2_run
            if detector._period_3_run > max_period_3:
                max_period_3 = detector._period_3_run
        return (max_period_1, max_period_2, max_period_3)

    @classmethod
    def resolve_threshold(cls, source_text) -> int:
        """按原文最长重复放宽阈值；无效原文时 longest = 0，结果仍为 THRESHOLD。"""
        if not isinstance(source_text, str) or source_text == "":
            longest = 0
        else:
            longest = max(cls.measure_runs(source_text))
        return max(cls.THRESHOLD, longest * cls.SOURCE_REPEAT_SCALE + cls.SOURCE_REPEAT_MARGIN)

    def check_window(self, text: str, window_size: int = 512) -> bool:
        """
        对已有文本的尾部窗口做一次性退化检测（非流式场景）。

        Args:
            text: 完整的输出文本。
            window_size: 检查的尾部字符数。

        Returns:
            True 表示尾部存在退化。
        """
        tail = text[-window_size:] if len(text) > window_size else text
        detector = DegradationDetector()
        return detector.feed(tail)
