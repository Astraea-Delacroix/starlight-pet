"""Time-of-day greetings & categorized shuffle-bag lines in gentle onee-san persona."""

from __future__ import annotations

import random
from datetime import datetime


class ShuffleBag:
    """Returns items in random order without repeating until the bag is exhausted."""

    def __init__(self, items: list[str]) -> None:
        self._source = list(items)
        self._bag: list[str] = []

    def next(self) -> str:
        if not self._source:
            return ""
        if not self._bag:
            self._bag = list(self._source)
            random.shuffle(self._bag)
        return self._bag.pop()


GREETINGS_BY_SLOT = {
    "dawn": [
        "早安呀～昨晚睡得好吗？今天也陪你慢慢写代码。",
        "晨光刚亮呢，先喝口温水再打开编辑器吧。",
    ],
    "morning": [
        "上午好～思路最清醒的时候，先攻克最难的那块逻辑吧。",
        "早安！星月已经帮你把状态看板盯好啦，有需要随时喊我。",
    ],
    "noon": [
        "快中午啦，记得去好好吃顿饭，代码不会自己跑掉的。",
        "午休时间到了哦，闭眼歇十分钟，下午调试 bug 会快很多～",
    ],
    "afternoon": [
        "下午好呀，来杯茶或者咖啡？遇到卡壳的地方我们一起拆解。",
        "写累了就伸个懒腰看看窗外，姐姐一直在这里陪着你呢。",
    ],
    "evening": [
        "晚上好～今天辛苦啦，记得适时做个 git commit 保存成果哦。",
        "夜色很美呢，配着星月紫樱的主题慢慢收尾吧。",
    ],
    "late_night": [
        "已经很晚啦……再看一会儿记得去睡觉哦，熬夜会让思维变脆的。",
        "夜深啦，别跟一个 stub 或者报错硬磕太久，明天醒来一眼就看穿了。",
        "护肝提醒～保存好代码早点休息吧，姐姐抱着猫猫抱枕等你。",
    ],
}

COMPANION_LINES = [
    "写累了就点一下 `🍰` 投喂我小零食，或者点 `📝` 记个待办吧～",
    "在气泡上滚动鼠标滚轮也能轻松翻页哦，一共有 6 张卡片呢！",
    "按住我可以随便拖动，拖到屏幕左侧还会自动镜像翻转哦。",
    "悄悄告诉你：连续编码 60 分钟，我会温柔提醒你喝水护眼的。",
    "遇到卡壳别慌，把问题拆成最小的一步，姐姐陪你一起推演。",
]

FULLSTACK_LINES = [
    "全栈小技巧：前后端联调 401/403 报错时，先看 Cookie 的 `SameSite` 和请求头，十有八九藏在那儿。",
    "调试心法：一次只改一个变量并马上验证，比一口气重写半个模块稳妥多啦。",
    "Git 小习惯：改大功能前开个分支，心里踏实，随时能回头。",
    "算法直觉：遇到复杂问题先画小例子走一遍，边界条件自然会跳出来。",
    "性能锦囊：排查卡顿先量再改（profile first），猜出来的瓶颈十有八九不是真凶。",
    "工程细节：写跨进程状态文件记得用临时文件 + 原子重命名（atomic replace），告别读到半截 JSON。",
    "小贴士：对话上下文超过 75% 时，可以试试 `/compact` 帮我们轻装上阵～",
]

SECURITY_LINES = [
    "网安小提醒：永远别把真实 API Key 或 Token 硬编码进仓库，先放进 `.env` 哦。",
    "密码学小知识：校验密码要用抗暴力破解的 `Argon2`/`bcrypt`，普通 SHA-256 可不行哦。",
    "Web 安全：防 SQL 注入最稳的是参数化查询（Prepared Statement），绝不要拼接用户输入。",
    "XSS 防线：输出到 HTML 前做上下文转义，再搭配严格的 CSP，双保险更安心～",
    "权限边界：永远别只信前端隐藏按钮，服务端必须对每个资源逐次校验身份与归属（防 IDOR）。",
    "SSRF 警惕：服务端代拉 URL 时要白名单协议、解析 IP 并拒绝私网/回环段，避免内网被探测。",
    "二进制安全：理解栈帧、内存边界和 ASLR/DEP，能让很多“玄学崩溃”变得一眼透明。",
]

PAT_LINES = [
    "唔……摸头的话，今天写代码会更顺手哦～",
    "喵呜～耳朵要被你摸塌啦，不过很舒服。",
    "嘿嘿，看在你这么乖的份上，再多陪你一会儿。",
    "星星发饰要歪掉啦～轻一点嘛。",
]

POKE_COMBO_LINES = [
    "呀！连戳三下会害羞的啦，快回去看终端！",
    "哼～再戳的话姐姐就要把你的报错高亮成粉色咯！",
    "呜哇！耳朵敏感区不许连点三下啦！",
]

TEASER_LINES = [
    "呼哇～晃来晃去的星光逗猫棒！抓到啦！",
    "喵呜！别晃太快啦，姐姐眼睛都要转圈圈了～",
    "嘿嘿，扑中咯！再陪我玩两秒嘛～",
]

TODO_DONE_LINES = [
    "太棒啦～又完成一项待办，好感度 +3！",
    "干得漂亮！划掉任务的感觉是不是超爽呀～",
    "乖乖表扬一下你，记得继续保持节奏哦！",
]

BREAK_REMINDER_LINES = [
    "已经连续专注 60 分钟啦～起身喝口温水、眺望一下窗外 20 秒吧。",
    "护眼小贴士：你的眼睛和肩膀都辛苦啦，活动一下再回来继续哦。",
]

COMPACT_ALERT_LINES = [
    "上下文已经 {pct:.0f}% 啦，建议用 `/compact` 整理一下记忆哦～",
    "记忆槽快满啦（{pct:.0f}%），压缩一下会更清爽、响应也更快呢。",
]

TOPIC_LABELS = {
    "all": "全部混合",
    "companion": "温柔陪伴",
    "fullstack": "全栈技巧",
    "security": "网安锦囊",
}

RESET_POS_LINE = "✦ 已复位到对话框右上角，会乖乖跟着你啦～"
MOVED_POS_LINE = "✦ 已记住新位置，会一直跟着对话框右上角哦～"


class DialogueManager:
    def __init__(self) -> None:
        self._bags = {
            "companion": ShuffleBag(COMPANION_LINES),
            "fullstack": ShuffleBag(FULLSTACK_LINES),
            "security": ShuffleBag(SECURITY_LINES),
            "all": ShuffleBag(COMPANION_LINES + FULLSTACK_LINES + SECURITY_LINES),
        }
        self._pat_bag = ShuffleBag(PAT_LINES)
        self._combo_bag = ShuffleBag(POKE_COMBO_LINES)
        self._teaser_bag = ShuffleBag(TEASER_LINES)
        self._todo_done_bag = ShuffleBag(TODO_DONE_LINES)
        self._break_bag = ShuffleBag(BREAK_REMINDER_LINES)
        self._compact_bag = ShuffleBag(COMPACT_ALERT_LINES)
        self._greet_bags = {k: ShuffleBag(v) for k, v in GREETINGS_BY_SLOT.items()}

    def current_slot(self) -> str:
        h = datetime.now().hour
        m = datetime.now().minute
        hm = h + m / 60.0
        if 5.0 <= hm < 9.0:
            return "dawn"
        if 9.0 <= hm < 11.5:
            return "morning"
        if 11.5 <= hm < 14.0:
            return "noon"
        if 14.0 <= hm < 18.0:
            return "afternoon"
        if 18.0 <= hm < 23.0:
            return "evening"
        return "late_night"

    def greeting(self) -> str:
        return self._greet_bags[self.current_slot()].next()

    def tip(self, topic: str = "all") -> str:
        bag = self._bags.get(topic) or self._bags["all"]
        return bag.next()

    def chat_or_greeting(self, topic: str = "all") -> str:
        if topic in ("fullstack", "security"):
            return self.tip(topic)
        if random.random() < 0.42:
            return self.greeting()
        return self.tip(topic)

    def pat(self) -> str:
        return self._pat_bag.next()

    def poke_combo(self) -> str:
        return self._combo_bag.next()

    def teaser_catch(self) -> str:
        return self._teaser_bag.next()

    def todo_done(self) -> str:
        return self._todo_done_bag.next()

    def break_reminder(self) -> str:
        return self._break_bag.next()

    def compact_alert(self, pct: float) -> str:
        return self._compact_bag.next().format(pct=pct)
