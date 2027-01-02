import os
import re
import gzip
import random
import xml.etree.ElementTree as ET
from collections import defaultdict

# ============================================================
# 文件配置
# ============================================================

TEST_FILE = "testcctv.txt"
UPSTREAM_FILE = "upstream.txt"
LOGO_M3U = "Hangzhou_Telecom_Unicast_ONLINE_LOGO.m3u"
MULTICAST_M3U = "Zhejiang_Multicast.m3u"
EPG_FILE = "epg.xml.gz"

OUTPUT_TXT = "jinhuatelecomiptv.txt"
OUTPUT_M3U = "jinhuatelecomiptv.m3u"

OUTPUT_ONE_TXT = "oneiptv.txt"
OUTPUT_ONE_M3U = "oneiptv.m3u"

OUTPUT_MIX_M3U = "jinhuatelecomiptv_mix.m3u"                 # RTP2HTTPD 原始兼容版
OUTPUT_MIX_TVBOX_M3U = "jinhuatelecomiptv_mix_tvbox.m3u"     # TVBox 专用版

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
# 频道名称归一化
# ============================================================

def normalize_name(name):

    name = name.strip().casefold()

    for suffix in ("高清", "标清"):

        if name.endswith(suffix):
            name = name[:-len(suffix)]
            break

    name = re.sub(
        r"[\W_]+",
        "",
        name,
        flags=re.UNICODE
    )

    return name


def quality_rank(name):

    name = name.strip()

    if name.endswith("高清"):
        return 3

    if name.endswith("标清"):
        return 1

    return 2


# ============================================================
# M3U 属性处理
# ============================================================

def get_attr(line, key):

    match = re.search(
        rf'(?:^|\s){re.escape(key)}="([^"]*)"',
        line
    )

    return match.group(1) if match else ""


def replace_attr(line, key, value):

    escaped = (
        str(value)
        .replace("&", "&amp;")
        .replace('"', "&quot;")
    )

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
# XMLTV EPG 解析
# ============================================================

def load_epg_mapping(filename):

    if not os.path.exists(filename):

        raise FileNotFoundError(
            f"找不到 EPG 文件：{filename}"
        )

    exact_map = {}
    normalized_candidates = defaultdict(set)

    print()
    print("========== XMLTV EPG 解析 ==========")

    with gzip.open(filename, "rb") as f:

        root = ET.parse(f).getroot()

    channels = root.findall(".//channel")

    if not channels:

        raise RuntimeError(
            "EPG 文件中没有找到任何 XMLTV channel"
        )

    for channel in channels:

        channel_id = (
            channel.get("id", "").strip()
        )

        if not channel_id:
            continue

        names = set()

        names.add(channel_id)

        for item in channel.findall("display-name"):

            display_name = (
                item.text or ""
            ).strip()

            if display_name:
                names.add(display_name)

        for name in names:

            exact_map.setdefault(
                name.casefold(),
                set()
            ).add(channel_id)

            key = normalize_name(name)

            if key:
                normalized_candidates[key].add(
                    channel_id
                )

    normalized_map = {}
    ambiguous = {}

    for key, ids in normalized_candidates.items():

        if len(ids) == 1:

            normalized_map[key] = next(iter(ids))

        else:

            ambiguous[key] = sorted(ids)

    print(f"XMLTV 频道数量：{len(channels)}")
    print(f"精确名称映射：{len(exact_map)}")
    print(f"唯一归一化映射：{len(normalized_map)}")
    print(f"歧义映射数量：{len(ambiguous)}")

    return exact_map, normalized_map, ambiguous


EPG_EXACT_MAP, EPG_NORMALIZED_MAP, EPG_AMBIGUOUS = (
    load_epg_mapping(EPG_FILE)
)


# ============================================================
# EPG ID 匹配
# ============================================================

epg_match_stats = {
    "exact": 0,
    "normalized": 0,
    "unmatched": 0,
    "ambiguous": 0,
}

epg_unmatched_names = set()


def match_epg_id(name):

    exact_ids = EPG_EXACT_MAP.get(
        name.casefold(),
        set()
    )

    if len(exact_ids) == 1:

        epg_match_stats["exact"] += 1

        return next(iter(exact_ids))

    if len(exact_ids) > 1:

        epg_match_stats["ambiguous"] += 1

        epg_unmatched_names.add(
            f"{name}（精确匹配存在多个 ID）"
        )

        return None

    key = normalize_name(name)

    if key in EPG_NORMALIZED_MAP:

        epg_match_stats["normalized"] += 1

        return EPG_NORMALIZED_MAP[key]

    if key in EPG_AMBIGUOUS:

        epg_match_stats["ambiguous"] += 1

        epg_unmatched_names.add(
            f"{name}（归一化匹配存在多个 ID）"
        )

        return None

    epg_match_stats["unmatched"] += 1

    epg_unmatched_names.add(name)

    return None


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


# ============================================================
# 获取频道元数据
# ============================================================

def get_logo_meta(name):

    meta = None

    if name in logo_map:

        meta = logo_map[name].copy()

    else:

        key = normalize_name(name)

        for logo_name, logo_meta in logo_map.items():

            if normalize_name(logo_name) == key:

                meta = logo_meta.copy()
                break

    if meta is None:

        meta = {
            "tvg-id": name,
            "tvg-name": name,
            "tvg-logo": "",
        }

    epg_id = match_epg_id(name)

    if epg_id:

        meta["tvg-id"] = epg_id

    return meta


# ============================================================
# 生成原有多源 M3U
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
                'catchup-source="?playseek=\( {(b)yyyyMMddHHmmss}- \){(e)yyyyMMddHHmmss}" '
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
# 统计回看清晰度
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
# 回看功能
# ============================================================

def build_catchup_source(unicast_url, for_tvbox=False):
    """
    生成回看地址。
    for_tvbox=False → RTP2HTTPD 兼容格式 {utc:YmdHMS}-{utcend:YmdHMS}
    for_tvbox=True  → TVBox 格式 \( {(b)yyyyMMddHHmmss}- \){(e)yyyyMMddHHmmss}
    """
    unicast_url = unicast_url.strip()

    separator = (
        "&" if "?" in unicast_url else "?"
    )

    if for_tvbox:
        time_format = (
            "playseek=\( {(b)yyyyMMddHHmmss}- \){(e)yyyyMMddHHmmss}"
        )
    else:
        time_format = (
            "playseek={utc:YmdHMS}-{utcend:YmdHMS}"
        )

    return (
        f"{unicast_url}{separator}"
        f"{time_format}"
        "&r2h-seek-tz=UTC-8"
    )


def add_catchup(extinf, unicast_url, for_tvbox=False):
    """
    给 EXTINF 添加 / 更新回看属性。
    只处理 catchup 和 catchup-source，其他属性完全不动。
    """
    # 删除原有回看属性，避免重复
    extinf = re.sub(
        r'\s+catchup="[^"]*"',
        "",
        extinf
    )

    extinf = re.sub(
        r'\s+catchup-source="[^"]*"',
        "",
        extinf
    )

    catchup_source = build_catchup_source(
        unicast_url,
        for_tvbox=for_tvbox
    )

    prefix, channel_name = extinf.split(",", 1)

    extinf = (
        f'{prefix} '
        f'catchup="default" '
        f'catchup-source="{catchup_source}",'
        f'{channel_name}'
    )

    return extinf


# ============================================================
# 检查组播文件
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


# ============================================================
# 生成混合 M3U（核心逻辑，支持两种格式）
# ============================================================

def generate_mix_m3u(for_tvbox=False):
    """
    生成混合列表。
    for_tvbox=False → 输出 jinhuatelecomiptv_mix.m3u（RTP2HTTPD 兼容）
    for_tvbox=True  → 输出 jinhuatelecomiptv_mix_tvbox.m3u（TVBox 专用）
    """
    mix_lines = []

    mix_lines.append(
        f'#EXTM3U x-tvg-url="{EPG_URL}"'
    )

    multicast_keys = set()
    added_keys = set()
    local_quality_stats = {
        "高清": 0,
        "未标注": 0,
        "标清": 0,
    }

    # ------------------------------------------------------------
    # 第一部分：组播频道优先
    # ------------------------------------------------------------
    for entry in multicast_entries:

        name = entry["name"]

        key = normalize_name(name)

        if key in added_keys:
            continue

        extinf = entry["extinf"]
        url = entry["url"]

        extinf = extinf.replace(
            "https://{{your_logo_address}}",
            LOGO_BASE
        )

        meta = get_logo_meta(name)

        # 强制统一 EPG ID
        extinf = replace_attr(
            extinf,
            "tvg-id",
            meta["tvg-id"]
        )

        # 统一 tvg-name
        extinf = replace_attr(
            extinf,
            "tvg-name",
            meta["tvg-name"]
        )

        # 更新 Logo
        if meta["tvg-logo"]:

            extinf = replace_attr(
                extinf,
                "tvg-logo",
                meta["tvg-logo"]
            )

        # 查找最佳单播回看地址
        unicast = best_unicast_by_key.get(key)

        if unicast:

            extinf = add_catchup(
                extinf,
                unicast["url"],
                for_tvbox=for_tvbox
            )

            if unicast["rank"] == 3:

                local_quality_stats["高清"] += 1

            elif unicast["rank"] == 1:

                local_quality_stats["标清"] += 1

            else:

                local_quality_stats["未标注"] += 1

        mix_lines.append(extinf)
        mix_lines.append(url)

        multicast_keys.add(key)
        added_keys.add(key)

    # ------------------------------------------------------------
    # 第二部分：组播没有的频道，用单播补全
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

        if key in multicast_keys:
            continue

        if key in supplemented_keys:
            continue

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
            selected_url,
            for_tvbox=for_tvbox
        )

        mix_lines.append(extinf)
        mix_lines.append(selected_url)

        supplemented_keys.add(key)
        added_keys.add(key)

    return mix_lines, multicast_keys, supplemented_keys, local_quality_stats, added_keys


# ============================================================
# 生成两份混合 M3U
# ============================================================

# 1. RTP2HTTPD 原始兼容版（保留 {utc} 格式）
mix_lines_r2h, multicast_keys, supplemented_keys, quality_stats, added_keys = generate_mix_m3u(for_tvbox=False)

with open(OUTPUT_MIX_M3U, "w", encoding="utf-8") as f:

    for line in mix_lines_r2h:
        f.write(line + "\n")


# 2. TVBox 专用版（使用 ${(b)} / ${(e)} 格式）
mix_lines_tvbox, _, _, _, _ = generate_mix_m3u(for_tvbox=True)

with open(OUTPUT_MIX_TVBOX_M3U, "w", encoding="utf-8") as f:

    for line in mix_lines_tvbox:
        f.write(line + "\n")


# ============================================================
# EPG 匹配统计
# ============================================================

print()
print("======================================")
print("EPG 频道 ID 匹配统计")
print("======================================")

print(
    f"精确匹配次数：{epg_match_stats['exact']}"
)

print(
    f"归一化匹配次数：{epg_match_stats['normalized']}"
)

print(
    f"未匹配次数：{epg_match_stats['unmatched']}"
)

print(
    f"歧义匹配次数：{epg_match_stats['ambiguous']}"
)

if epg_unmatched_names:

    print()
    print("未匹配或存在歧义的频道：")

    for name in sorted(epg_unmatched_names):

        print(f"  - {name}")


# 输出报告文件
with open(
    "epg_unmatched.txt",
    "w",
    encoding="utf-8"
) as f:

    for name in sorted(epg_unmatched_names):

        f.write(name + "\n")


# ============================================================
# 输出 IPTV 统计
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
print(f"混合 M3U（RTP2HTTPD 兼容）：{OUTPUT_MIX_M3U}")
print(f"混合 M3U（TVBox 专用）：{OUTPUT_MIX_TVBOX_M3U}")

print("--------------------------------------")

print(f"组播频道：{multicast_count}")
print(f"单播补全：{unicast_supplement_count}")
print(f"混合总频道：{len(added_keys)}")

print("--------------------------------------")

print(f"回看 IP：{ONE_IP}")
print("RTP2HTTPD 回看时间格式：{utc:YmdHMS}-{utcend:YmdHMS}")
print("TVBox 回看时间格式：\( {(b)yyyyMMddHHmmss}- \){(e)yyyyMMddHHmmss}")
print("回看时区处理：r2h-seek-tz=UTC-8")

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
