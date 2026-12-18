"""Safety and reference rules independent of the generative planner."""

import re
import unicodedata

from backend.inquiry.experiments import LABEL, Stop, clarify
from backend.inquiry.planner import Plan

NUM = r"([+-]?(?:\d+(?:\.\d+)?|\.\d+))"
ANGLE = r"(?:发射角度?|角度|仰角|角|angle)"
SPEED = r"(?:(?<!风)(?:发射速度|初速度|初速|速度)|(?<!wind)(?:launch)?speed)"
UNIT = r"(?:m/s|米每秒|米/秒|mps)"
KEEP = r"(?:不变|固定|保持原样|保持不变|不动|别动|不要变)"
MOD = r"(?:提高|调高|调低|降低|设|调|改|变|增加|减少|加|减|变更)(?:至|为|成|到)?"
UP = r"(?:增加|提高|调高|升高|加上?|抬高|上调|increase(?:by)?)"
DOWN = r"(?:减去|降低|减小|减少|下调|调低|减|decrease(?:by)?)"
REF = r"(?:第|#)([0-9]+|[零一二三四五六七八九十两])(?:次|组|轮|号)?(?:实验)?"
INDEX = {ch: i for i, ch in enumerate("零一二三四五六七八九十")} | {"两": 2}
OBJECTS = {
    "cotton": r"棉花团?|棉球|棉絮|cotton(?:ball|wool)?",
    "watermelon": r"西瓜|watermelon",
    "pingpong": r"乒乓球|(?:ping-?pong|tabletennis)(?:ball)?",
    "basketball": r"篮球|basketball",
    "baseball": r"棒球|baseball",
    "ball": r"实验球|标准球|普通球|小球|(?:lab|standard)?ball",
}
OBJECT = "|".join(f"(?P<{key}>{value})" for key, value in OBJECTS.items())
FOCUS_WORDS = r"这条|这根|这个点|这一点|此处|这里|此时|这颗|选中|选的|选取的|该条|这组|这一个|这次选|(?<!其)它(?!们)|this(?:one|shot|curve|point|flight|path|trajectory)|selected|(?<![tw])here|atthis(?:time|point)"
VACUUM = r"(?:关掉?|关闭|取消|不要|无|不考虑|忽略|没有|去掉)(?:空气)?阻力|真空|无空气|(?:no|without|disable|turnoff)(?:air)?(?:drag|resistance)|vacuum"
AIR = r"(?:开启|打开|加上|考虑|有|加入|启用|带)(?:空气)?阻力|(?:在)?空气中|有空气|(?:with|enable|turnon)(?:air)?(?:drag|resistance)|inair"
COMPARE = r"比较|对比|对照|分别|谁|哪个|哪种|哪个更|哪一个|各自|差距|为什么.*不一样|是否比|是不是比|compare|versus|vs|which|farther|further"
TRANSITION = r"(?:调到|改到|改成|变为|增加到|改为|降低到|提高到|提升到|升到|减到|降到|加到|变成|调至|调整为|到|to)"


def objects(q):
    return list(dict.fromkeys(m.lastgroup for m in re.finditer(OBJECT, q)))


def pointing(q):
    return bool(re.search(FOCUS_WORDS, q))


def remove_pointer(q):
    return re.sub(
        r"(?:以|用|在|把|从|让|取|按|基于|选择|沿用)?(?:我)?(?:"
        + FOCUS_WORDS
        + r")(?:的)?(?:那条|这条)?(?:轨迹|曲线|物体|小球|实验|方案)?(?:为基础|出发|上|的|继续)?",
        "",
        q,
    )


def probe_question(q):
    return (
        pointing(q)
        and re.search(
            r"为什么|怎么|多少|有多|多快|多高|多大|快慢|受力|方向|谁快|谁更|分析|读数|查看|测量|how|why|what|which",
            q,
        )
        and not re.search(MOD + NUM + r"|换成|改成|再发射|增加|减少", q)
    )


def trace_reference(text):
    """Distinguish A–F on the current plot from persistent condition IDs #0, #1…"""
    s = unicodedata.normalize("NFKC", text).strip()
    ref = r"(?:轨迹|曲线|组|trace|curve|trajectory)?\s*([A-F])(?:\s*(?:组|轨迹|曲线))?"
    pair = re.fullmatch(
        r"(?:请)?(?:比较|对比|对照|compare)?\s*"
        + ref
        + r"\s*(?:、|,|和|与|对|跟|比|and|vs\.?)\s*"
        + ref
        + r"(?:\s*(?:的|两组|两条|这两组|之间|射程|高度|时间|为什么|有什么|有何|飞得|更远|更近|更高|哪个|谁|多少|区别|差别|差异|不同|相差|差|呢|了|吗|[?!。？！,]))*",
        s,
        re.IGNORECASE,
    )
    if pair:
        return [ord(v.upper()) - 65 for v in pair.groups()], s
    match = re.search(r"(?<![a-zA-Z])" + ref + r"(?![a-zA-Z])", s)
    if match and (
        re.search(r"轨迹|曲线|组|基于|用|把|选|从|的|采用|最高点|落点|为基础|以", s)
        or re.search(r"curve|trace|trajectory", match[0])
    ):
        return [ord(match[1]) - 65], s[: match.start()] + "这条轨迹" + s[match.end() :]
    return [], s


def _spoken_number(match):
    value = match[0]
    if "点" in value:
        whole, fraction = value.split("点", 1)
        return _chinese_integer(whole) + "." + "".join(str(INDEX[c]) for c in fraction)
    return _chinese_integer(value)


def _chinese_integer(value):
    if "百" in value:
        h, value = value.split("百")
        result = 100 * INDEX.get(h, 1)
        value = value.lstrip("零")
    else:
        result = 0
    if "十" in value:
        tens, ones = value.split("十")
        result += 10 * INDEX.get(tens, 1) + INDEX.get(ones, 0)
    else:
        result += INDEX.get(value, 0)
    return str(result)


def normalized(text):
    s = unicodedata.normalize("NFKC", text).lower().replace("−", "-")
    s = re.sub("空气阻力(?:关掉|关闭|取消)", "关闭空气阻力", s)
    s = re.sub("空气阻力(?:打开|开启)", "开启空气阻力", s)
    s = re.sub("有和没有(?:空气)?阻力", "有无空气阻力", s)
    s = re.sub("有和没有空气", "有无空气", s)
    s = re.sub(r"(" + ANGLE + "|" + SPEED + r")\s*\+(?=\s*\d)", r"\1增加", s)
    spoken = r"(?:[一二三四五六七八九两]百零?)?(?:[一二三四五六七八九两]?十[一二三四五六七八九]?|[零一二三四五六七八九两])|[一二三四五六七八九两]百"
    # Units disambiguate spoken numbers from 下一次、这一点 and other references.
    s = re.sub(
        r"(?:"
        + spoken
        + r")(?:点[零一二三四五六七八九]+)?(?=\s*(?:度|°|米|m/s|[、，,和与]\s*[零一二三四五六七八九两十百\d]))",
        _spoken_number,
        s,
    )
    s = re.sub(r"(?<=第)(?:" + spoken + r")(?=次|组|轮|号)", _spoken_number, s)
    s = re.sub(
        r"((?:"
        + SPEED
        + "|"
        + ANGLE
        + r")(?:设为|调整为|为|调到|改成|再加|加|减)?)("
        + spoken
        + r")(?=$|[,、。]|和|与)",
        lambda m: m[1] + _chinese_integer(m[2]),
        s,
    )
    s = re.sub(r"每秒\s*(\d+(?:\.\d+)?)\s*米", r"\1米每秒", s)
    s = re.sub(r"(?<=\d)\s*°?\s*(?:degrees?|deg)\b", "°", s)
    s = re.sub(r"(?<=\d|°|度)\s*[,、]\s*(?=\d)", "|", s)
    s = s.removesuffix(".")
    return re.sub(r"[，,。？?!！\s、；;]", "", s)


def number(s):
    return int(s) if s.isdigit() else INDEX[s]


def keep(q, key):
    pattern = SPEED if key == "speed_mps" else ANGLE
    return bool(
        re.search(
            pattern
            + KEEP
            + "|(?:固定|锁定|不改变?|不动|不要动|不要改变?|保持)"
            + pattern
            + r"(?![0-9])|(?:keep|fix)(?:the)?"
            + pattern,
            q,
        )
    )


def signed(q):
    return -1 if re.search(r"减|降低|调低|下调|decrease|逆风|headwind", q) else 1


def history_action(q):
    refs = [number(s) for s in re.findall(REF, q)]
    if len(refs) > 2:
        clarify("请指定要比较的两个实验编号。")
    if q in (
        "撤销",
        "撤销上一步",
        "撤销上次",
        "撤销上次修改",
        "还原上一步",
        "恢复上一步",
        "回退",
        "回退一步",
        "undo",
    ):
        return Plan(action="undo")
    if q in ("重置", "恢复初始", "恢复默认", "重置实验", "恢复初始状态", "reset"):
        return Plan(action="reset")
    if q in ("与初始比较", "和初始比较", "跟最开始比", "与初始状态比较"):
        return Plan(action="compare", refs=[0])
    if re.search("恢复|还原|重置", q) and re.search(r"只|仅", q):
        fields = [
            name
            for name, expression in (
                ("angle_deg", ANGLE),
                ("speed_mps", SPEED),
                ("projectile", "物体|球种"),
            )
            if re.search(r"(?:只|仅)(?:把|将)?(?:恢复|还原|重置)?" + expression, q)
        ]
        if fields and (len(refs) == 1 or "初始" in q):
            return Plan(action="set", refs=refs or [0], copy_fields=fields)
    if refs and re.fullmatch(
        r"(?:恢复|回到|恢复到|回退到|切换到|还原到|restore)"
        + REF
        + r"(?:的)?(?:条件|参数|设置|状态)?",
        q,
    ):
        return Plan(action="restore", refs=refs)
    if (
        refs
        and re.search("比较|对比|相比|compare|比起来", q)
        and not re.search(MOD + "[-+0-9]|为什么|因为|原因|归因", q)
    ):
        return Plan(action="compare", refs=refs)
    if (
        len(refs) == 1
        and re.search("多少|是什么|查看|显示|回顾|几度|什么参数", q)
        and not re.search("为基础|基础上|改成|打中|命中|设置为", q)
    ):
        return Plan(action="explain", refs=refs)
    if q in ("更远是因为角度吗", "是因为角度吗", "为什么这次更远", "更远是因为速度吗"):
        return Plan(action="attribute")
    return None


def preflight(text, pending):
    q = normalized(text)
    if (
        len(objects(q)) > 1
        and re.search(r"还是|或者|或是|或|\bor\b", text, re.IGNORECASE)
        and not re.search(COMPARE, q)
    ):
        clarify("请选一种要发射的物体，或明确要求对比它们。")
    if not q:
        clarify("请输入一个实验条件或物理问题。")
    if re.search(r"\d{15,}", q):
        raise Stop("请使用实验范围内的数值。")
    if re.search(r"侧风|横风|crosswind", q):
        raise Stop("当前模型只支持沿发射方向的顺风和逆风，无法模拟侧风。")
    if re.search(r"风", q) and re.search(r"向左|向右|左吹|右吹", q):
        clarify("风向按发射方向定义。请选择顺风或逆风，并注明风速。")
    if re.search(r"有无(?:空气)?阻力|真空.*空气|空气.*真空", q) and re.search(
        r"(?:逆风|顺风)[1-9]", q
    ):
        clarify("有风时无法只对比空气条件。请改为静风，或只比较两种风速。")
    if re.search(r"木星|金星|水星|jupiter|venus|mercury", q):
        raise Stop("当前实验只支持地球、月球和火星。")
    if re.search(
        r"足球|保龄球|网球|气球|羽毛|石头|football|soccer|tennisball|balloon|feather",
        q.replace("tabletennisball", ""),
    ):
        raise Stop("当前可以发射实验球、棉花、西瓜、乒乓球、篮球和棒球。")
    if (
        re.search(r"风向|风速|逆风|顺风", q)
        and re.search(r"切换到月球|月球上", q)
        and not re.search("关|停|无风|静风|取消", q)
    ):
        raise Stop("月球无大气，不能施加风。")
    if probe_question(q):
        return Plan(action="probe")
    if re.search(
        r"不要换|别换|不换成|不要改成|别改成|不要切换|不要调到|不要设置|(?:donot|don't)(?:set|switch|replace)",
        q,
    ):
        clarify("请告诉我要保留的条件和希望执行的修改。")
    if (
        pointing(q)
        and re.search(r"(?:采用|应用|用|选|切换到|恢复|use|adopt)", q)
        and not remove_pointer(q).strip("采应选用择这")
    ):
        return Plan(action="restore")
    if re.search(r"质量|mass", q) and re.search(
        r"拆分|分离|互换|隔离|外形|swap|isolate|shape", q
    ):
        if len(objects(q)) != 2:
            clarify("请指定要拆分质量和外形的两个物体。")
        return Plan(
            action="mass_test", values=objects(q), **_conditions(q), **_launch_fields(q)
        )
    if len(objects(q)) > 1 and not re.search(
        COMPARE + r"|有无|换成|改成|替换为|换为|instead|replace", q
    ):
        clarify("你想换成哪一种物体，还是比较它们的射程？")
    action = history_action(q)
    if action:
        return action
    pick = re.fullmatch(
        r"(?:用|采用|选用|选择|恢复|恢复到|切到|切换到)(?:刚才|上轮|上一轮)?(?:飞得|射程)?(最高|最远|最近)(?:的)?(?:那|这)?(?:一)?(?:组|条|个)(?:轨迹|设置|参数)?(?:做下一次实验|再做一次|再试一次|继续)?",
        q,
    )
    if pick:
        return Plan(
            action="restore",
            pick={"最远": "farthest", "最高": "highest", "最近": "shortest"}[pick[1]],
        )
    if pending:
        if q in (
            "只调角度",
            "调整角度",
            "调角度",
            "角度",
            "只调速度",
            "调整速度",
            "调速度",
            "速度",
        ):
            prev = goal(normalized(pending))
            if prev and prev.solve_for is None:
                return prev.model_copy(
                    update={"solve_for": "angle_deg" if "角" in q else "speed_mps"}
                )
        if q in ("顺风", "逆风", "headwind", "tailwind"):
            m = re.search(
                r"风速(?:度)?(?:调到|为|设为|改成)?" + NUM, normalized(pending)
            )
            if m:
                return Plan(
                    action="set", drag=True, wind_mps=signed(q) * abs(float(m[1]))
                )
        m = re.fullmatch(NUM + r"(?:度|°|m/s|米每秒)?", q)
        if m and re.search("一点|一些|稍|多点|少点", pending):
            if re.search(SPEED, pending) and not re.search(ANGLE, pending):
                return Plan(
                    action="set", delta_speed_mps=signed(pending) * abs(float(m[1]))
                )
            if re.search(ANGLE, pending) and not re.search(SPEED, pending):
                return Plan(
                    action="set", delta_angle_deg=signed(pending) * abs(float(m[1]))
                )
    if (
        re.search(r"风速(?:度)?(?:调到|为|改成|设为)?[+-]?\d", q)
        and re.search("顺风.*逆风|逆风.*顺风", q)
        and not re.search("对比|比较|分别|各|两组", q)
    ):
        clarify("同一组实验只能有一个风向。要顺风、逆风，还是比较两组？")
    if re.search(
        r"(?:稍微|稍稍|一点|一些|一点点|一些些|alittle|abit|slightly)", q
    ) and not re.search(r"\d", q):
        if re.search(ANGLE, q):
            clarify("发射角要改变多少度？请给出增量或明确的目标角度。")
        if re.search(SPEED, q):
            clarify("初速度要改变多少 m/s？请给出增量或明确的目标速度。")
        clarify("想改变速度还是角度？请指定变量和数值。")
    if (
        re.search(VACUUM, q)
        and re.search(
            r"(?:顺风|逆风|headwind|tailwind)(?:of)?[1-9]|[1-9]\d*(?:m/s|米每秒)(?:的)?(?:顺风|逆风|headwind|tailwind)",
            q,
        )
        and not re.search("比较|对比", q)
    ):
        clarify("无阻力时风不起作用。要保留空气阻力并施加风，还是关闭两者？")
    if re.search(r"风速(?:度)?(?:调到|为|改成|设为)?[1-9]", q) and not re.search(
        r"顺风|逆风|方向|对比|比较", q
    ):
        clarify("风向是顺风还是逆风？")
    for k, pattern in (("angle_deg", ANGLE), ("speed_mps", SPEED)):
        if keep(q, k) and re.search(
            pattern + "(?:再)?(?:" + MOD + NUM + "|加倍|翻倍|减半|升高|抬高)", q
        ):
            clarify(f"你同时要求保持和修改{LABEL[k]}，请确认要执行哪一个。")
    return None


def goal(q):
    """Do not let the model replace a requested target with a feasible target."""
    match = re.search(NUM + r"(?:米|m)(?!/|每秒|ps)", q)
    if not match or not re.search("打中|命中|靶|目标|射到|飞到|达到|target|hit", q):
        return None
    p = {"action": "target", "target_m": float(match[1])}
    v = re.search(NUM + UNIT, q)
    a = re.search(NUM + r"(?:度|°)", q)
    if v and not re.search("风", q):
        p["speed_mps"] = float(v[1])
    if a:
        p["angle_deg"] = float(a[1])
    fixed_speed = (
        keep(q, "speed_mps")
        or "speed_mps" in p
        or bool(re.search(r"(?:只|求|调整|调节|多大)(?:改|调)?" + ANGLE, q))
    )
    fixed_angle = (
        keep(q, "angle_deg")
        or "angle_deg" in p
        or bool(re.search(r"(?:只|求|调整|调节|多大)(?:改|调)?" + SPEED, q))
    )
    if fixed_angle and fixed_speed:
        clarify("速度和角度都固定了。你想放开哪一个变量来命中目标？")
    if fixed_speed:
        p["solve_for"] = "angle_deg"
    if fixed_angle:
        p["solve_for"] = "speed_mps"
    if "低角" in q or "低抛" in q:
        p["branch"] = "low"
    if "高角" in q or "高抛" in q:
        p["branch"] = "high"
    return Plan(**p)


def verify(text, p, base):
    """Catch silent clamping, invented deltas and unexpected field edits before simulation."""
    q = normalized(text)
    if p.action in ("reject", "clarify"):
        return
    if p.action != "target" and (p.target_m is not None or p.solve_for or p.branch):
        clarify("请先确定打靶约束，不能把目标距离当作发射参数。")
    if p.action not in ("sweep", "material_test", "mass_test") and (p.axis or p.values):
        clarify("请指定一组目标参数，或说明要扫描的变量。")
    if p.action == "sweep" and p.axis in p.model_dump(exclude_none=True):
        fixed = getattr(p, p.axis)
        if fixed != getattr(base, p.axis):
            clarify("同一参数不能既固定又扫描，请明确取值。")
    if p.action not in ("set", "sweep", "target", "material_test", "mass_test") and any(
        getattr(p, f) is not None
        for f in (*LABEL, "delta_speed_mps", "delta_angle_deg", "speed_factor")
    ):
        clarify("历史查询与条件修改请分两次进行。")
    if len(p.refs) > 1 and p.action not in ("compare", "attribute"):
        clarify("要以哪一次实验为起点？")
    if p.action in ("set", "target", "sweep", "material_test", "mass_test"):
        mentioned = objects(q)
        if p.action in ("material_test", "mass_test") or p.axis == "projectile":
            if mentioned and p.values != mentioned:
                clarify("请确认要比较的物体和顺序。")
        elif (
            p.projectile is not None
            and text
            and p.projectile not in mentioned
            and p.projectile != base.projectile
        ):
            clarify("没有识别出对应的物体，请从物体栏选择。")
        elif (
            mentioned
            and p.action == "set"
            and (p.projectile or base.projectile) != mentioned[-1]
        ):
            clarify("提交的物体与指令不符，请确认要发射哪一种。")
        if (
            text
            and p.drag is not None
            and p.drag != base.drag
            and not re.search(r"风|空气|真空|阻力|air|wind|drag|vacuum|resistance", q)
        ):
            clarify("这次请求没有指定空气条件，请确认是否要切换阻力。")
        for k, pattern in (("angle_deg", ANGLE), ("speed_mps", SPEED)):
            v = getattr(p, k)
            delta = getattr(p, "delta_" + k)
            if keep(q, k) and (
                delta
                or (v is not None and v != getattr(base, k))
                or (k == "speed_mps" and p.speed_factor not in (None, 1))
                or p.axis == k
                or p.solve_for == k
            ):
                clarify(f"该操作会改动要求保持的{LABEL[k]}，请明确要修改的变量。")
            m = re.search(pattern + r"(?:再)?(" + UP + "|" + DOWN + ")" + NUM, q)
            if m and p.action == "set" and not q[m.end() :].startswith("%"):
                expected = float(m[2]) * signed(m[1])
                if delta != expected and v != getattr(base, k) + expected:
                    clarify(
                        f"请确认是否要把{LABEL[k]}改为 {getattr(base, k) + expected:g}。"
                    )
            m = re.search(
                pattern
                + r"(?:设为|设成|改为|改成|调到|提高到|降低到|变为|设置为|调成)"
                + NUM,
                q,
            )
            if m and p.action == "set":
                requested = float(m[1])
                if v != requested and (
                    delta is None or getattr(base, k) + delta != requested
                ):
                    clarify(f"请确认{LABEL[k]}目标值是否为 {requested:g}。")


def verify_model(text, p, start, pending):
    """A valid schema alone does not give the planner permission to change fields."""
    if p.action in ("clarify", "reject"):
        return
    if "mass_from" in p.model_fields_set:
        clarify("请在物体参数中选择质量来源，或指定两个物体做质量与外形对照。")
    q = normalized(text)
    if p.action in ("undo", "reset", "restore") and not (
        p.pick
        or p.refs
        or pointing(q)
        or re.search(r"撤销|回退|恢复|还原|重置|undo|reset|restore|revert|startover", q)
    ):
        clarify("请确认是否需要恢复之前的实验。")
    if p.action not in ("set", "sweep", "material_test", "mass_test", "target"):
        return
    if pending and not re.search(r"角|速度|初速|环境|阻力|风|speed|angle|wind", q):
        q = normalized(pending) + q
    for field, words in (
        (
            "speed_mps",
            SPEED + "|" + UNIT + r"|提速|减速|加速|快|慢|倍|faster|slower|double",
        ),
        ("angle_deg", ANGLE + r"|(?<=\d)度|°|抬高|压低|degrees?|steeper|flatter"),
        ("environment", r"地球|火星|月球|星球|环境|earth|mars|moon|planet|gravity"),
        ("wind_mps", r"风|空气|真空|阻力|wind|air|vacuum|drag|resistance"),
    ):
        changed = getattr(p, field) not in (None, getattr(start, field))
        changed |= bool(getattr(p, "delta_" + field, None))
        if field == "speed_mps":
            changed |= p.speed_factor not in (None, 1)
        if changed and not re.search(words, q):
            clarify(f"这条指令没有明确要求更改{LABEL[field]}。请确认要修改的条件。")
    explicit = _conditions(q)
    if (
        p.axis != "environment"
        and explicit.get("environment")
        and (p.environment or start.environment) != explicit["environment"]
    ):
        clarify("请确认要使用哪个星球的条件。")
    if p.action == "set":
        fixed = _launch_fields(q)
        for key in ("angle_deg", "speed_mps"):
            expected = fixed.get(key)
            if "delta_" + key in fixed:
                expected = getattr(start, key) + fixed["delta_" + key]
            if key == "speed_mps" and "speed_factor" in fixed:
                expected = start.speed_mps * fixed["speed_factor"]
            if expected is None:
                continue
            chosen = getattr(p, key)
            if chosen is None:
                chosen = getattr(start, key) + (getattr(p, "delta_" + key) or 0)
                if key == "speed_mps" and p.speed_factor is not None:
                    chosen *= p.speed_factor
            if abs(chosen - expected) > 1e-6:
                clarify(f"请确认{LABEL[key]}目标值是否为 {expected:g}。")


def _simple(q):
    """Small, deliberately conservative grammar for standalone commands."""
    history = history_action(q)
    if history:
        return history
    if q in (
        "飞得越高就越远吗",
        "飞得越高就飞得越远吗",
        "飞得越高越远吗",
        "飞得高就更远吗",
    ):
        return Plan(action="sweep", axis="angle_deg", values=[30, 45, 60, 75])
    wind = re.fullmatch(
        r"比较逆风" + NUM + UNIT + "无风和顺风" + NUM + UNIT + r"(?:的射程)?", q
    )
    if wind:
        return Plan(
            action="sweep",
            axis="wind_mps",
            values=[-float(wind[1]), 0, float(wind[2])],
            drag=True,
        )
    optimum = re.fullmatch(
        r"(?:开启空气阻力)?(?:加|设置|施加)?(逆风|顺风)"
        + NUM
        + UNIT
        + r"(?:下)?(?:什么|哪个|多少|多大)(?:发射)?角度(?:能|会)?(?:射|飞|打)(?:得)?最远",
        q,
    )
    if optimum:
        return Plan(
            action="sweep",
            axis="angle_deg",
            values=[15, 30, 45, 60, 75],
            drag=True,
            wind_mps=signed(q) * float(optimum[2]),
        )
    w = re.fullmatch(r"(?:开启空气阻力)?(?:加|设置|施加)?(逆风|顺风)" + NUM + UNIT, q)
    if w:
        return Plan(action="set", wind_mps=signed(q) * float(w[2]), drag=True)
    if q in ("关闭空气阻力", "无阻力", "关闭阻力"):
        return Plan(action="set", drag=False, wind_mps=0)
    if q in ("开启空气阻力", "开启阻力", "打开空气阻力"):
        return Plan(action="set", drag=True)
    if q in ("速度翻倍", "初速度翻倍", "速度加倍"):
        return Plan(action="set", speed_factor=2)
    for name, env in (("地球", "earth"), ("火星", "mars"), ("月球", "moon")):
        if re.fullmatch("(?:换到|切换到|搬到|改到|迁移到)" + name, q):
            return Plan(action="set", environment=env)
    g = goal(q)
    if g and not re.search("阻力|风|月球|火星", q):
        return g
    fields = {}
    rest = q
    if rest.startswith("从初始实验#0出发"):
        fields["refs"] = [0]
        rest = rest.removeprefix("从初始实验#0出发")
    for key, pattern, unit in (
        ("speed_mps", SPEED, UNIT),
        ("angle_deg", ANGLE, r"(?:°|度)"),
    ):
        m = re.match(
            "(?:把|将)?"
            + pattern
            + "(?:再)?("
            + MOD
            + "|"
            + UP
            + "|"
            + DOWN
            + ")?"
            + NUM
            + unit
            + "?",
            rest,
        )
        if m:
            op = m[1] or ""
            relative = re.fullmatch(UP + "|" + DOWN, op)
            fields[("delta_" if relative else "") + key] = float(m[2]) * (
                signed(op) if relative else 1
            )
            rest = rest[m.end() :]
    if fields and rest in ("", "更远是因为角度吗", "其他不变", "其它不变"):
        return Plan(action="set", **fields)
    return Plan(
        action="clarify",
        reason="暂时无法可靠解析，请用明确的速度、角度或上方示例重试。",
    )


def bind_references(q, p, journal):
    """Record numbers have exact semantics; the LLM does not get to renumber them."""
    if p.action not in (
        "set",
        "sweep",
        "material_test",
        "mass_test",
        "target",
        "restore",
        "attribute",
        "compare",
        "explain",
    ):
        return p
    explicit = [number(s) for s in re.findall(REF, q)]
    if not explicit and re.search(
        r"初始(?:值|条件|状态|设置|速度|角度|实验)|最开始", q
    ):
        explicit = [0]
    if not explicit and re.search(
        r"(?:以|用|恢复到|回到|基于|跟|和|与)(?:上一次|上一轮|上次)", q
    ):
        if len(journal.path) < 2:
            clarify("当前没有上一次实验，请先修改一个条件。")
        explicit = [journal.path[-2]]
    if explicit:
        if len(explicit) == 1 and p.action in ("restore", "set"):
            if re.search(
                r"(?:只|仅)(?:将|把|恢复|还原|重置)?" + ANGLE, q
            ) and not re.search(MOD + NUM, q):
                p = p.model_copy(update={"copy_fields": ["angle_deg"]})
            elif re.search(
                r"(?:只|仅)(?:将|把|恢复|还原|重置)?" + SPEED, q
            ) and not re.search(MOD + NUM, q):
                p = p.model_copy(update={"copy_fields": ["speed_mps"]})
        if p.copy_fields and p.action == "restore":
            p = p.model_copy(update={"action": "set"})
        p = p.model_copy(update={"refs": explicit, "pick": None})
    return p


def explicit_start(text):
    """Parse a stated initial pair separately from the final intervention."""
    match = re.search(
        r"(?:从|由|from)\s*(地球|月球|火星|earth|moon|mars)?\s*(?:速度|初速度)?\s*"
        + NUM
        + r"\s*"
        + UNIT
        + r"[\s，,、/]*(?:发射角度?|角度)?\s*"
        + NUM
        + r"\s*(?:°|度|deg(?:rees?)?)\s*(?:改到|调到|改成|变为|变成|到|改为|to)",
        text.lower(),
    )
    if not match:
        return {}
    env, speed, angle = match.groups()
    out = {"speed_mps": float(speed), "angle_deg": float(angle)}
    if env:
        out["environment"] = {"地球": "earth", "月球": "moon", "火星": "mars"}.get(
            env, env
        )
    return out


def _conditions(q):
    """Read named settings before stripping connective words or punctuation."""
    out = {}
    envs = re.findall("地球|月球|火星|earth|moon|mars", q)
    if envs:
        env = envs[-1]
        out["environment"] = {"地球": "earth", "月球": "moon", "火星": "mars"}.get(
            env, env
        )
    if re.search(VACUUM, q):
        out.update(drag=False, wind_mps=0.0)
    elif re.search(AIR, q):
        out["drag"] = True
    wind = re.search(r"(顺风|逆风|headwind|tailwind)(?:风速|为|of)?" + NUM, q)
    before = re.search(NUM + UNIT + r"(?:的)?(顺风|逆风|headwind|tailwind)", q)
    if wind or before:
        raw = wind[2] if wind else before[1]
        kind = wind[1] if wind else before[2]
        if float(raw) < 0:
            clarify("指定风向后请给出非负的风速大小。")
        out.update(drag=True, wind_mps=signed(kind) * float(raw))
    elif re.search(
        r"静风|无风|取消风|风停|停风|风速(?:为|改为|设为|调到)?0(?:m/s|米每秒)?$|nowind|stillair",
        q,
    ):
        out["wind_mps"] = 0.0
    return out


def _launch_fields(q):
    result = {}
    q = re.sub(
        r"(?:从|由|from)(?:地球|月球|火星|earth|moon|mars)?(?:速度|初速度)?"
        + NUM
        + UNIT
        + r"[/|]?(?:发射角度?|角度)?"
        + NUM
        + r"(?:°|度)(?:改到|调到|改成|变为|变成|到|改为|to)",
        "",
        q,
    )
    for name, pattern, unit in (
        ("angle_deg", ANGLE, r"(?:度|°|deg(?:rees?)?)"),
        ("speed_mps", SPEED, UNIT),
    ):
        if name == "speed_mps" and re.search(
            pattern + r"(?:翻倍|加倍|减半)|(?:double|halve)(?:the)?" + pattern, q
        ):
            result["speed_factor"] = 0.5 if re.search("减半|halve", q) else 2.0
            continue
        transition = re.search(
            pattern + r"(?:从|由|from)" + NUM + unit + "?" + TRANSITION + NUM,
            q,
        )
        if not transition:
            transition = re.search(
                r"(?:从|由|from)" + NUM + unit + TRANSITION + NUM + unit,
                q,
            )
        if transition:
            result[name] = float(transition[2])
            continue
        relative_note = re.search(
            pattern
            + r"[^()]{0,10}\(("
            + UP
            + "|"
            + DOWN
            + r"|\+|-)"
            + NUM
            + unit
            + r"\)",
            q,
        )
        if relative_note:
            operator = relative_note[1]
            result["delta_" + name] = float(relative_note[2]) * (
                -1 if operator == "-" else signed(operator)
            )
            continue
        after = re.search(
            pattern
            + r"(?:直接|再|调整|设置)?("
            + MOD
            + "|"
            + UP
            + "|"
            + DOWN
            + r"|为|到|设定为|设置为|调整为|调至|降到|提升到|减到|改至|to|at|by|[=])?"
            + NUM
            + r"(%?)",
            q,
        )
        prior = re.search(
            r"(increase|decrease|raise|lower)(?:the)?" + pattern + r"by" + NUM, q
        )
        short = re.search(
            r"(?:再|继续)?(" + UP + "|" + DOWN + r"|add|subtract)" + NUM + unit, q
        )
        if prior:
            delta = float(prior[2]) * (-1 if prior[1] in ("lower", "decrease") else 1)
            if q[prior.end() :].startswith("%"):
                if name != "speed_mps":
                    clarify("请用度数说明角度增量。")
                result["speed_factor"] = 1 + delta / 100
            else:
                result["delta_" + name] = delta
        elif (
            short
            and not after
            and (name == "angle_deg" or not re.search(r"风|wind", q))
        ):
            result["delta_" + name] = float(short[2]) * (
                -1 if short[1] == "subtract" else signed(short[1])
            )
        elif after:
            op, value, percent = after.groups()
            relative = bool(re.fullmatch(UP + "|" + DOWN, op or ""))
            if percent:
                if name == "angle_deg" or not relative:
                    clarify("请明确百分比是相对初速度增加还是减少。")
                result["speed_factor"] = 1 + signed(op) * float(value) / 100
            else:
                result[("delta_" if relative else "") + name] = float(value) * (
                    signed(op) if relative else 1
                )
        else:
            unit_value = re.search(NUM + unit, q)
            if unit_value and (name == "angle_deg" or not re.search(r"风|wind", q)):
                result[name] = float(unit_value[1])
    return result


def _grid(q):
    """Find a list with one unit. A speed followed by an angle is not a list."""
    for axis, unit in (("angle_deg", r"(?:°|度|degrees?)"), ("speed_mps", UNIT)):
        numbers = re.search(
            r"(?<![\d.])(?:[+-]?\d+(?:\.\d+)?"
            + unit
            + r"?(?:\||和|与|and|以及))+[+-]?\d+(?:\.\d+)?"
            + unit,
            q,
        )
        if numbers:
            values = [float(x) for x in re.findall(NUM, numbers[0])]
            if len(values) > 6:
                clarify("一次最多比较六组条件，请缩小取值列表。")
            return axis, values, q.replace(numbers[0], "")
    return None


def offline(q):
    """Compose bounded bilingual commands with UI references. Unknown turns ask first."""
    if pointing(q):
        q = remove_pointer(q)
        if not q or q in ("采用", "选择", "试一下", "发射", "use", "adopt"):
            return Plan(action="restore")
    basic = _simple(q)
    if basic.action != "clarify" and not objects(q):
        return basic

    objs = objects(q)
    opts = _conditions(q)
    compare = re.search(COMPARE, q)
    if compare and re.search(r"逆风|顺风|headwind|tailwind", q):
        wind_steps = list(
            re.finditer(
                r"(逆风|顺风|headwind|tailwind)(?:风速|为|of)?"
                + NUM
                + UNIT
                + r"?|(静风|无风|nowind)",
                q,
            )
        )
        if len(wind_steps) >= 2:
            if len(wind_steps) > 6 or len(objs) > 1:
                clarify("风速对照需要固定一种物体，最多比较六种风速。")
            if any(m[2] and float(m[2]) < 0 for m in wind_steps):
                clarify("指定风向后请使用非负的风速大小。")
            winds = [signed(m[1]) * float(m[2]) if m[1] else 0 for m in wind_steps]
            opts.pop("wind_mps", None)
            opts["drag"] = True
            if objs:
                opts["projectile"] = objs[0]
            for m in wind_steps:
                q = q.replace(m[0], "")
            return Plan(
                action="sweep",
                axis="wind_mps",
                values=winds,
                **opts,
                **_launch_fields(q),
            )
    grid = _grid(q)
    if grid:
        axis, values, rest = grid
        if len(objs) > 1:
            clarify("检测到多种物体和多组发射参数，请先固定其中一项。")
        if objs:
            opts["projectile"] = objs[0]
        fixed = _launch_fields(rest)
        if axis in fixed:
            clarify("同一参数不能既固定又扫描，请明确取值。")
        return Plan(action="sweep", axis=axis, values=values, **opts, **fixed)
    if re.search(r"物体不变|不要换|不换物体|别换|保持物体", q) and objs:
        clarify("物体要保持不变还是换成新物体？")
    if re.search(r"改|设|增加|减|设置|调", q) and re.search(
        r"直径|质量|密度|体积|重量|重力加速度|阻力系数", q
    ):
        return Plan(
            action="reject",
            reason="当前使用六种固定的物体预设，不能单独修改物体常数或重力。",
        )

    # Preserve the explicit order of the requested objects, e.g. “cotton vs watermelon”.
    if len(objs) >= 2 and (compare or re.search("有无|有和无|真空和|空气和", q)):
        if re.search(
            r"有无|有和无|真空.*空气|空气.*真空|有(?:空气)?阻力.*无(?:空气)?阻力|无(?:空气)?阻力.*有(?:空气)?阻力|有空气.*(?:没有|无)空气|(?:没有|无)空气.*有空气|air.*vacuum|vacuum.*air|withandwithout",
            q,
        ):
            opts.pop("drag", None)
            if not re.search(r"无风|静风|nowind", q):
                opts.pop("wind_mps", None)
            return Plan(
                action="material_test", values=objs, **opts, **_launch_fields(q)
            )
        return Plan(
            action="sweep", axis="projectile", values=objs, **opts, **_launch_fields(q)
        )
    if objs:
        opts["projectile"] = objs[-1]

    if re.search(
        r"有无(?:空气)?阻力|无阻力.*有阻力|有阻力.*无阻力|(?:有|没有)空气.*(?:没有|有)空气|withandwithout(?:air)?(?:resistance|drag)",
        q,
    ):
        opts.pop("drag", None)
        return Plan(
            action="sweep",
            axis="drag",
            values=[False, True],
            **opts,
            **_launch_fields(q),
        )
    if compare:
        worlds = list(
            dict.fromkeys(
                {"地球": "earth", "火星": "mars", "月球": "moon"}.get(e, e)
                for e in re.findall("地球|月球|火星|earth|mars|moon", q)
            )
        )
        if len(worlds) > 1:
            opts.pop("environment", None)
            return Plan(
                action="sweep",
                axis="environment",
                values=worlds,
                **opts,
                **_launch_fields(q),
            )
        if re.search(r"比较|对比|对照|分别|compare|versus|vs", q):
            return Plan(
                action="clarify",
                reason="请写明要对比的物体、环境或至少两个不同的参数值。",
            )

    fixed = _launch_fields(q)
    goal_plan = goal(q)
    if goal_plan:
        return Plan(**(goal_plan.model_dump(exclude_none=True) | opts))
    if (
        re.search(r"最远|最优|optimal|farthest", q)
        and re.search(r"角|angle|度", q)
        and "angle_deg" not in fixed
    ):
        return Plan(
            action="sweep",
            axis="angle_deg",
            values=[15, 30, 45, 60, 75],
            **opts,
            **fixed,
        )
    if re.search(
        r"为什么|为何|怎么会|为什么是|解释下|why|如何理解|受力|原理|是多少|会怎样|什么原因|是什么",
        q,
    ) and not re.search(r"调到|改为|换成|调整|迁移|比较|改成|加到|发射|切换到|设为", q):
        return Plan(action="explain")
    if len(objs) > 1 and not re.search("改成|换成|换为|替换为", q):
        return basic
    if opts or fixed:
        if re.search(
            r"不要|别|取消修改|暂不|不想|不需要|donot|don't",
            re.sub(
                r"别动|别改|别变|不要动|不要改|不要变|不要空气阻力|不要阻力|(?:donot|don't)(?:touch|change)(?:the)?(?:angle|speed|environment|planet)",
                "",
                q,
            ),
        ):
            return basic
        if re.search(r"顺风|逆风|headwind|tailwind", q) and "wind_mps" not in opts:
            clarify("请给出风速大小，单位 m/s。")
        return Plan(action="set", **opts, **fixed)
    return basic
