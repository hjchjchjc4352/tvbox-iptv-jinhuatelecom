import os
import re
import random

# ============================================================
# 文件配置
# ============================================================

TEST_FILE = "testcctv.txt"
UPSTREAM_FILE = "upstream.txt"
LOGO_M3U = "Hangzhou_Telecom_Unicast_ONLINE_LOGO.m3u"
MULTICAST_M3U = "Zhejiang_Multicast.m3u"

OUTPUT_TXT = "jinhuatelecomiptv.txt"
OUTPUT_M3U = "jinhuatelecomiptv.m3u"

OUTPUT_ONE_TXT = "oneiptv.txt"
OUTPUT_ONE_M3U = "oneiptv.m3u"

OUTPUT_MIX_M3U = "jinhuatelecomiptv_mix.m3u"

EPG_URL = "https://myepg.org/EPG/Zhejiang_Unicast.xml.gz"

# ============================================================
# 单播 IP 配置
# ============================================================

DEFAULT_IPS = [
    "115.233.43.100",
    "115.233.43.101",
    "115.233.43.103",
    "115.233.43.104",
    "115.233.43.105",
    "115.233.43.106",
    "115.233.43.107",
    "115.233.43.108",
    "115.233.43.110",
    "115.233.43.111",
]

ONE_IP = "115.233.43.111"

# ============================================================
# FCC 配置
# ============================================================

FCC_IP = "115.233.43.70"
FCC_PORT = 8027
FCC_TYPE = "huawei"

# ============================================================
# 特殊频道
# ============================================================

SPECIAL_CHANNEL = "金华新闻综合"
TARGET_GENRE = "地方标清,#genre#"

LOGO_BASE = (
    "https://raw.githubusercontent.com/"
    "LionixQ/Zhejiang_Telecom_IPTV/main"
)

# ============================================================
# 回看时间格式
# ============================================================

# rtp2httpd M3U 短格式：
# 节目开始：{utc:YmdHMS}
# 节目结束：{utcend:YmdHMS}
#
# Web Player 和第三方播放器均使用这一格式。
#
# 原始 M3U 的 append 模式使用 Web Player 长格式：
# 节目开始：${(b)yyyyMMddHHmmss|UTC}
# 节目结束：${(e)yyyyMMddHHmmss|UTC}

CATCHUP_SHORT_FORMAT = (
    "{utc:YmdHMS}-{utcend:YmdHMS}"
)

CATCHUP_LONG_FORMAT = (
    "${(b)yyyyMMddHHmmss|UTC}-"
    "${(e)yyyyMMddHHmmss|UTC}"
)

# ============================================================
# 频道名称处理
# ============================================================

def normalize_name(name):
    """
    频道名称归一化。

    以下名称会被认为是同一个频道：

    CCTV1综合高清
    CCTV1综合标清
    CCTV1综合

    同时忽略名称中的空格、连接符等差异。
    """

    name = name.strip().casefold()

    # 仅删除末尾的清晰度标记
    for suffix in ("高清", "标清"):
        if name.endswith(suffix):
            name = name[:-len(suffix)]
            break

    # 去除标点、空格等
    name = re.sub(
        r"[\W_]+",
        "",
        name,
        flags=re.UNICODE
    )

    return name


def quality_rank(name):
    """
    回看地址优先级：

    高清         = 3
    未标注清晰度 = 2
    标清         = 1
    """

    name = name.strip()

    if name.endswith("高清"):
        return 3

    if name.endswith("标清"):
        return 1

    return 2


def get_attr(line, key):

    match = re.search(
        rf'(?:^|\s){re.escape(key)}="([^"]*)"',
        line
    )

    return match.group(1) if match else ""


def replace_attr(line, key, value):
    """
    替换或增加 EXTINF 属性。
    """

    escaped = value.replace('"', "&quot;")

    pattern = (
        rf'(\s{re.escape(key)}=")[^"]*(")'
    )

    if re.search(pattern, line):

        return re.sub(
            pattern,
            lambda m: m.group(1) + escaped + m.group(2),
            line,
            count=1
        )

    prefix, name = line.split(",", 1)

    return (
        f'{prefix} {key}="{escaped}",{name}'
    )


# ============================================================
# 回看地址生成
# ============================================================

def build_catchup_source(live_url):
    """
    根据选中的高清/标清单播地址生成完整 RTSP 回看地址。

    回看 IP 固定使用 ONE_IP。

    使用 rtp2httpd 官方 M3U 短格式时间占位符：

    {utc:YmdHMS}       = 节目开始时间
    {utcend:YmdHMS}    = 节目结束时间

    该格式同时兼容：
    1. rtp2httpd 内置 Web Player
    2. 支持标准 Catchup 的第三方播放器

    不在这里额外添加 r2h-seek-tz。
    """

    live_url = live_url.strip()

    match = re.match(
        r"^rtsp://[^/]+(/[^?]*)",
        live_url,
        flags=re.IGNORECASE
    )

    if not match:
        return ""

    path = match.group(1)

    if not path.startswith("/PLTV"):
        return ""

    return (
        f"rtsp://{ONE_IP}:554{path}"
        f"?playseek={CATCHUP_SHORT_FORMAT}"
    )


def add_catchup(extinf, live_url):
    """
    为频道添加完整 RTSP 回看地址。
    """

    catchup_url = build_catchup_source(live_url)

    if not catchup_url:
        return extinf

    # 删除已有回看属性，避免重复
    prefix, name = extinf.split(",", 1)

    prefix = re.sub(
        r'\s+catchup="[^"]*"',
        "",
        prefix
    )

    prefix = re.sub(
        r'\s+catchup-source="[^"]*"',
        "",
        prefix
    )

    prefix += (
        ' catchup="default"'
        f' catchup-source="{catchup_url}"'
    )

    return prefix + "," + name


# ============================================================
# 读取 testcctv.txt
# ============================================================

test_map = {}
test_full_urls = {}

if os.path.exists(TEST_FILE):

    with open(TEST_FILE, "r", encoding="utf-8") as f:

        for line in f:

            line = line.strip()

            if "," not in line:
                continue

            name, url = line.split(",", 1)

            test_full_urls.setdefault(
                name, []
            ).append(url)

            if "/PLTV" in url:

                base = url.split(
                    "/PLTV", 1
                )[1]

                test_map.setdefault(
                    name, []
                ).append(base)


# ============================================================
# 读取单播 TXT
# ============================================================

with open(UPSTREAM_FILE, "r", encoding="utf-8") as f:

    upstream_lines = [
        line.strip()
        for line in f
        if line.strip()
    ]


existing_channels = set()

for line in upstream_lines:

    if "," in line and not line.endswith("#genre#"):

        existing_channels.add(
            line.split(",", 1)[0]
        )


# ============================================================
# 插入金华新闻综合
# ============================================================

final_lines = []
inserted = False

for line in upstream_lines:

    final_lines.append(line)

    if line == TARGET_GENRE and not inserted:

        if (
            SPECIAL_CHANNEL not in existing_channels
            and SPECIAL_CHANNEL in test_full_urls
        ):

            for url in test_full_urls[SPECIAL_CHANNEL]:

                final_lines.append(
                    f"{SPECIAL_CHANNEL},{url}"
                )

            inserted = True


# ============================================================
# 生成多源 TXT
# ============================================================

output_lines = []

for line in final_lines:

    if line.endswith(",#genre#"):

        output_lines.append(line)
        continue

    if "," in line and "/PLTV" in line:

        name, url = line.split(",", 1)

        # 金华新闻综合保持原样
        if name == SPECIAL_CHANNEL:

            output_lines.append(line)
            continue

        base = url.split("/PLTV", 1)[1]

        bases = test_map.get(
            name,
            [base]
        )

        for b in bases:

            ips = DEFAULT_IPS.copy()
            random.shuffle(ips)

            for ip in ips:

                output_lines.append(
                    f"{name},rtsp://{ip}:554/PLTV{b}"
                )

    else:

        output_lines.append(line)


with open(OUTPUT_TXT, "w", encoding="utf-8") as f:

    for line in output_lines:
        f.write(line + "\n")


# ============================================================
# 读取单播 Logo M3U
# ============================================================

logo_map = {}

if os.path.exists(LOGO_M3U):

    with open(LOGO_M3U, "r", encoding="utf-8") as f:

        for line in f:

            line = line.strip()

            if not line.startswith("#EXTINF"):
                continue

            if "," not in line:
                continue

            name = line.split(",", 1)[1].strip()

            logo_map[name] = {
                "tvg-id": get_attr(line, "tvg-id") or name,
                "tvg-name": get_attr(line, "tvg-name") or name,
                "tvg-logo": get_attr(line, "tvg-logo"),
            }


def get_logo_meta(name):

    if name in logo_map:
        return logo_map[name]

    key = normalize_name(name)

    for logo_name, meta in logo_map.items():

        if normalize_name(logo_name) == key:
            return meta

    return {
        "tvg-id": name,
        "tvg-name": name,
        "tvg-logo": "",
    }


# ============================================================
# 生成原有多源 M3U
# catchup="append"
# 使用 UTC 长格式占位符
# ============================================================

def write_original_m3u(output_file, source_lines):

    with open(output_file, "w", encoding="utf-8") as f:

        f.write(
            f'#EXTM3U x-tvg-url="{EPG_URL}"\n'
        )

        current_group = ""

        for line in source_lines:

            if line.endswith(",#genre#"):

                current_group = line.replace(
                    ",#genre#", ""
                )

                continue

            if "," not in line:
                continue

            name, url = line.split(",", 1)

            meta = get_logo_meta(name)

            f.write(
                '#EXTINF:-1 '
                'catchup="append" '
                f'catchup-source="?playseek={CATCHUP_LONG_FORMAT}" '
                f'tvg-id="{meta["tvg-id"]}" '
                f'tvg-name="{meta["tvg-name"]}" '
                f'tvg-logo="{meta["tvg-logo"]}" '
                f'group-title="{current_group}",'
                f'{name}\n'
            )

            f.write(url + "\n")


# ============================================================
# 生成多源 M3U
# ============================================================

write_original_m3u(
    OUTPUT_M3U,
    output_lines
)


# ============================================================
# 生成 oneiptv.txt（单源版）
# ============================================================

one_lines = []
seen_channels = set()

for line in output_lines:

    if line.endswith(",#genre#"):

        one_lines.append(line)
        continue

    if "," not in line:
        continue

    name, url = line.split(",", 1)

    if not url.startswith(f"rtsp://{ONE_IP}:"):
        continue

    if name in seen_channels:
        continue

    seen_channels.add(name)
    one_lines.append(line)


with open(OUTPUT_ONE_TXT, "w", encoding="utf-8") as f:

    for line in one_lines:
        f.write(line + "\n")


# ============================================================
# 生成 oneiptv.m3u
# ============================================================

write_original_m3u(
    OUTPUT_ONE_M3U,
    one_lines
)


# ============================================================
# 建立单播回看索引
# 同一频道优先选择高清地址
# ============================================================

best_unicast_by_key = {}

for line in one_lines:

    if line.endswith(",#genre#"):
        continue

    if "," not in line:
        continue

    name, url = line.split(",", 1)

    key = normalize_name(name)

    if not key:
        continue

    rank = quality_rank(name)

    old = best_unicast_by_key.get(key)

    if old is None or rank > old["rank"]:

        best_unicast_by_key[key] = {
            "name": name,
            "url": url,
            "rank": rank,
        }


# ============================================================
# 统计高清、普通、标清匹配情况
# ============================================================

quality_stats = {
    "高清": 0,
    "未标注": 0,
    "标清": 0,
}


# ============================================================
# 转换组播 URL
# ============================================================

def convert_multicast_url(url):

    url = url.strip()

    # 上游原始模板：
    # http://{{your_udpxy_address}}/udp/233.x.x.x:5140

    match = re.search(
        r"/udp/((?:\d{1,3}\.){3}\d{1,3}:\d+)",
        url
    )

    if match:

        multicast_address = match.group(1)

        return (
            f"rtp://{multicast_address}"
            f"?fcc={FCC_IP}:{FCC_PORT}"
            f"&fcc-type={FCC_TYPE}"
        )

    # 兼容已经是 rtp:// 的组播地址
    if url.startswith("rtp://"):

        if "fcc=" not in url:

            separator = (
                "&" if "?" in url else "?"
            )

            url += (
                f"{separator}fcc={FCC_IP}:{FCC_PORT}"
                f"&fcc-type={FCC_TYPE}"
            )

        return url

    raise ValueError(
        f"无法识别的组播 URL：{url}"
    )


# ============================================================
# 解析组播 M3U
# ============================================================

def parse_multicast_m3u(filename):

    entries = []

    with open(filename, "r", encoding="utf-8") as f:

        lines = [
            line.strip()
            for line in f
            if line.strip()
        ]

    i = 0

    while i < len(lines):

        line = lines[i]

        if not line.startswith("#EXTINF"):

            i += 1
            continue

        if "," not in line:

            i += 1
            continue

        name = line.split(",", 1)[1].strip()

        j = i + 1

        while (
            j < len(lines)
            and lines[j].startswith("#")
        ):
            j += 1

        if j >= len(lines):
            break

        url = lines[j]

        entries.append({
            "name": name,
            "extinf": line,
            "url": convert_multicast_url(url),
        })

        i = j + 1

    return entries


# ============================================================
# 生成组播 + 单播补全混合 M3U
# ============================================================

if not os.path.exists(MULTICAST_M3U):

    raise FileNotFoundError(
        f"找不到组播文件：{MULTICAST_M3U}"
    )


multicast_entries = parse_multicast_m3u(
    MULTICAST_M3U
)

if not multicast_entries:

    raise RuntimeError(
        "组播 M3U 没有解析到任何频道，停止生成混合 M3U"
    )


mix_lines = []

mix_lines.append(
    f'#EXTM3U x-tvg-url="{EPG_URL}"'
)

multicast_keys = set()
added_keys = set()

# ------------------------------------------------------------
# 第一部分：组播频道优先
# ------------------------------------------------------------

for entry in multicast_entries:

    name = entry["name"]
    key = normalize_name(name)

    # 避免组播源内部重复
    if key in added_keys:
        continue

    extinf = entry["extinf"]
    url = entry["url"]

    # 替换上游 Logo 占位符
    extinf = extinf.replace(
        "https://{{your_logo_address}}",
        LOGO_BASE
    )

    # 优先使用单播 Logo 信息
    meta = get_logo_meta(name)

    if meta["tvg-logo"]:

        extinf = replace_attr(
            extinf,
            "tvg-logo",
            meta["tvg-logo"]
        )

    # 查找对应单播回看地址
    unicast = best_unicast_by_key.get(key)

    if unicast:

        # 高清优先，标清兜底
        extinf = add_catchup(
            extinf,
            unicast["url"]
        )

        if unicast["rank"] == 3:
            quality_stats["高清"] += 1

        elif unicast["rank"] == 1:
            quality_stats["标清"] += 1

        else:
            quality_stats["未标注"] += 1

    mix_lines.append(extinf)
    mix_lines.append(url)

    multicast_keys.add(key)
    added_keys.add(key)


# ------------------------------------------------------------
# 第二部分：组播没有的频道，用单播补全
# 同样使用高清优先的回看/直播地址
# ------------------------------------------------------------

current_group = ""
supplemented_keys = set()

for line in one_lines:

    if line.endswith(",#genre#"):

        current_group = line.replace(
            ",#genre#", ""
        )

        continue

    if "," not in line:
        continue

    name, url = line.split(",", 1)

    key = normalize_name(name)

    if not key:
        continue

    # 组播已有的频道不再补入
    if key in multicast_keys:
        continue

    # 同一频道只补一次
    if key in supplemented_keys:
        continue

    # 从最优索引中取地址，而不是直接使用当前遍历地址
    best = best_unicast_by_key.get(key)

    if not best:
        continue

    selected_name = best["name"]
    selected_url = best["url"]

    meta = get_logo_meta(selected_name)

    extinf = (
        '#EXTINF:-1 '
        f'tvg-id="{meta["tvg-id"]}" '
        f'tvg-name="{meta["tvg-name"]}" '
        f'tvg-logo="{meta["tvg-logo"]}" '
        f'group-title="{current_group}",'
        f'{selected_name}'
    )

    extinf = add_catchup(
        extinf,
        selected_url
    )

    mix_lines.append(extinf)
    mix_lines.append(selected_url)

    supplemented_keys.add(key)
    added_keys.add(key)


# ============================================================
# 写入混合 M3U
# ============================================================

with open(OUTPUT_MIX_M3U, "w", encoding="utf-8") as f:

    for line in mix_lines:
        f.write(line + "\n")


# ============================================================
# 输出统计
# ============================================================

multicast_count = len(multicast_keys)

unicast_supplement_count = len(
    supplemented_keys
)

print()
print("======================================")
print("IPTV 同步转换完成")
print("======================================")

print(f"多源 TXT：{OUTPUT_TXT}")
print(f"多源 M3U：{OUTPUT_M3U}")
print(f"单源 TXT：{OUTPUT_ONE_TXT}")
print(f"单源 M3U：{OUTPUT_ONE_M3U}")
print(f"混合 M3U：{OUTPUT_MIX_M3U}")

print("--------------------------------------")

print(f"组播频道：{multicast_count}")
print(f"单播补全：{unicast_supplement_count}")
print(f"混合总频道：{len(added_keys)}")

print("--------------------------------------")

print(f"回看 IP：{ONE_IP}")
print("混合 M3U 回看模式：catchup=default")
print("多源 M3U 回看模式：catchup=append")
print(f"混合 M3U 时间格式：{CATCHUP_SHORT_FORMAT}")
print(f"多源 M3U 时间格式：{CATCHUP_LONG_FORMAT}")
print("时间时区：UTC")

print("--------------------------------------")

print(
    f"回看优先使用高清：{quality_stats['高清']} 个"
)

print(
    f"回看使用未标注清晰度：{quality_stats['未标注']} 个"
)

print(
    f"回看退回标清：{quality_stats['标清']} 个"
)

print("--------------------------------------")
print(f"FCC：{FCC_IP}:{FCC_PORT} ({FCC_TYPE})")
print("======================================")
