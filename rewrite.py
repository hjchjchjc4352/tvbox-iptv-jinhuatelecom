
import os
import re
import random
from urllib.parse import urlsplit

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

# 单源和回看暂时使用这个 IP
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

# 组播 Logo 的备用地址
LOGO_BASE = (
    "https://raw.githubusercontent.com/"
    "LionixQ/Zhejiang_Telecom_IPTV/main"
)

# ============================================================
# 通用函数
# ============================================================

def normalize_name(name):
    """
    频道名称归一化。

    例如：
    CCTV1综合
    CCTV-1综合

    归一化后均为：
    cctv1综合
    """
    name = name.strip().casefold()
    return re.sub(r"[\W_]+", "", name, flags=re.UNICODE)


def get_attr(line, key):
    match = re.search(
        rf'(?:^|\s){re.escape(key)}="([^"]*)"',
        line
    )
    return match.group(1) if match else ""


def replace_attr(line, key, value):
    """
    替换 EXTINF 中的指定属性。
    """
    escaped = value.replace('"', "&quot;")

    pattern = rf'(\s{re.escape(key)}=")[^"]*(")'

    if re.search(pattern, line):
        return re.sub(
            pattern,
            lambda m: m.group(1) + escaped + m.group(2),
            line,
            count=1
        )

    prefix, name = line.split(",", 1)
    return f'{prefix} {key}="{escaped}",{name}'


def build_catchup_source(live_url):
    """
    根据直播 RTSP 地址生成回看地址。

    回看固定使用 ONE_IP。
    使用 rtp2httpd 官方时间占位符格式。
    """

    try:
        parsed = urlsplit(live_url)

        if parsed.scheme.lower() != "rtsp":
            return ""

        if not parsed.path:
            return ""

        query = parsed.query

        playseek = (
            "playseek="
            "{utc:YmdHMS}-{utcend:YmdHMS}"
        )

        if query:
            query = query + "&" + playseek
        else:
            query = playseek

        return (
            f"rtsp://{ONE_IP}:554"
            f"{parsed.path}?{query}"
        )

    except Exception:
        return ""


def add_catchup(extinf, live_url):
    """
    为频道添加完整 RTSP 回看地址。
    """

    catchup_url = build_catchup_source(live_url)

    if not catchup_url:
        return extinf

    prefix, name = extinf.split(",", 1)

    # 删除可能存在的旧回看属性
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

            test_full_urls.setdefault(name, []).append(url)

            if "/PLTV" in url:
                base = url.split("/PLTV", 1)[1]

                test_map.setdefault(name, []).append(base)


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
        existing_channels.add(line.split(",", 1)[0])


# ============================================================
# 插入特殊频道：金华新闻综合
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

        # 金华新闻综合保持原来的地址
        if name == SPECIAL_CHANNEL:
            output_lines.append(line)
            continue

        base = url.split("/PLTV", 1)[1]

        bases = test_map.get(name, [base])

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

            key = normalize_name(name)

            logo_map[key] = {
                "tvg-id": get_attr(line, "tvg-id") or name,
                "tvg-name": get_attr(line, "tvg-name") or name,
                "tvg-logo": get_attr(line, "tvg-logo"),
            }


def get_logo_meta(name):

    key = normalize_name(name)

    return logo_map.get(key, {
        "tvg-id": name,
        "tvg-name": name,
        "tvg-logo": "",
    })


# ============================================================
# 生成 M3U 的通用函数
# ============================================================

def write_unicast_m3u(output_file, source_lines):

    with open(output_file, "w", encoding="utf-8") as f:

        f.write(
            f'#EXTM3U x-tvg-url="{EPG_URL}"\n'
        )

        current_group = ""

        for line in source_lines:

            if line.endswith(",#genre#"):
                current_group = line.replace(",#genre#", "")
                continue

            if "," not in line:
                continue

            name, url = line.split(",", 1)

            meta = get_logo_meta(name)

            extinf = (
                '#EXTINF:-1 '
                f'tvg-id="{meta["tvg-id"]}" '
                f'tvg-name="{meta["tvg-name"]}" '
                f'tvg-logo="{meta["tvg-logo"]}" '
                f'group-title="{current_group}",'
                f'{name}'
            )

            extinf = add_catchup(extinf, url)

            f.write(extinf + "\n")
            f.write(url + "\n")


# ============================================================
# 生成多源 M3U
# ============================================================

write_unicast_m3u(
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

write_unicast_m3u(
    OUTPUT_ONE_M3U,
    one_lines
)


# ============================================================
# 读取单源频道，建立频道映射
# ============================================================

unicast_map = {}

for line in one_lines:

    if line.endswith(",#genre#") or "," not in line:
        continue

    name, url = line.split(",", 1)

    key = normalize_name(name)

    if key not in unicast_map:
        unicast_map[key] = {
            "name": name,
            "url": url,
        }


# ============================================================
# 解析组播 M3U
# ============================================================

def convert_multicast_url(url):
    """
    将上游 udpxy 模板转换为 rtp2httpd 原始 RTP URL。

    不使用 127.0.0.1
    不使用路由器 LAN IP
    不重复指定 r2h-ifname
    """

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

    # 兼容上游已经是 rtp:// 的情况
    if url.startswith("rtp://"):

        if "fcc=" not in url:

            separator = "&" if "?" in url else "?"

            url += (
                f"{separator}fcc={FCC_IP}:{FCC_PORT}"
                f"&fcc-type={FCC_TYPE}"
            )

        return url

    raise ValueError(
        f"无法识别的组播 URL：{url}"
    )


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

        # 寻找当前 EXTINF 对应的播放地址
        j = i + 1

        while j < len(lines) and lines[j].startswith("#"):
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
multicast_keys = set()
added_keys = set()

mix_lines.append(
    f'#EXTM3U x-tvg-url="{EPG_URL}"'
)


# ------------------------------------------------------------
# 第一部分：组播频道优先
# ------------------------------------------------------------

for entry in multicast_entries:

    name = entry["name"]
    key = normalize_name(name)

    # 避免组播源内部出现重复频道
    if key in added_keys:
        continue

    extinf = entry["extinf"]
    url = entry["url"]

    # 组播源 Logo 占位符替换成上游仓库 Logo 地址
    extinf = extinf.replace(
        "https://{{your_logo_address}}",
        LOGO_BASE
    )

    # 如果单播 Logo M3U 中存在相同频道，
    # 优先使用单播 Logo 信息
    meta = get_logo_meta(name)

    if meta["tvg-logo"]:
        extinf = replace_attr(
            extinf,
            "tvg-logo",
            meta["tvg-logo"]
        )

    # 找到对应单播频道后，添加 RTSP 回看地址
    unicast = unicast_map.get(key)

    if unicast:

        extinf = add_catchup(
            extinf,
            unicast["url"]
        )

    mix_lines.append(extinf)
    mix_lines.append(url)

    multicast_keys.add(key)
    added_keys.add(key)


# ------------------------------------------------------------
# 第二部分：组播没有的频道，用单播补全
# ------------------------------------------------------------

current_group = ""

for line in one_lines:

    if line.endswith(",#genre#"):
        current_group = line.replace(",#genre#", "")
        continue

    if "," not in line:
        continue

    name, url = line.split(",", 1)

    key = normalize_name(name)

    # 组播已有的频道不再重复添加
    if key in multicast_keys:
        continue

    # 防止单播补全时重复
    if key in added_keys:
        continue

    meta = get_logo_meta(name)

    extinf = (
        '#EXTINF:-1 '
        f'tvg-id="{meta["tvg-id"]}" '
        f'tvg-name="{meta["tvg-name"]}" '
        f'tvg-logo="{meta["tvg-logo"]}" '
        f'group-title="{current_group}",'
        f'{name}'
    )

    extinf = add_catchup(extinf, url)

    mix_lines.append(extinf)
    mix_lines.append(url)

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

unicast_supplement_count = (
    len(added_keys) - multicast_count
)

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
print(f"回看 IP：{ONE_IP}")
print("回看时间格式：{utc:YmdHMS}-{utcend:YmdHMS}")
print("FCC：", f"{FCC_IP}:{FCC_PORT}", FCC_TYPE)
print("======================================")
