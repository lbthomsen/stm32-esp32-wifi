#!/usr/bin/env python3
"""Generate the ESP-AT and ESP-Hosted architecture diagrams (docs/*.svg).

Plain SVG with no CSS and no external fonts, so browsers and MediaWiki draw
them the same. Run: python3 docs/make_architecture_svgs.py
"""

import os
from xml.sax.saxutils import escape

W, H = 1000, 770
FONT = "DejaVu Sans, Arial, Helvetica, sans-serif"

STM = dict(box_fill="#eaf1fb", box_stroke="#2b5fa8", row_stroke="#2b5fa8", title="#1d3a6b")
ESP = dict(box_fill="#e8f5ee", box_stroke="#23845a", row_stroke="#23845a", title="#155a3c")
TCP = dict(fill="#fde3c4", stroke="#d9731a")
HW = dict(fill="#e3e7ec", stroke="#6b7785")
TEXT = "#1f2933"
SUB = "#4a5563"

BOX_Y, BOX_H = 205, 470
LEFT_X, RIGHT_X, BOX_W = 40, 560, 400
ROW_H, ROW_GAP, INSET = 54, 12, 20
BOTTOM_ROW_Y = BOX_Y + BOX_H - INSET - ROW_H


def text(x, y, s, size=14, weight="normal", fill=TEXT, anchor="middle", style=""):
    st = f' font-style="{style}"' if style else ""
    return (f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" '
            f'font-weight="{weight}" fill="{fill}" text-anchor="{anchor}"{st}>{escape(s)}</text>')


def rect(x, y, w, h, fill, stroke, rx=8, sw=2, dash=None):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" ry="{rx}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')


def row(x, y, w, title, sub, kind, colours):
    if kind == "tcp":
        fill, stroke = TCP["fill"], TCP["stroke"]
    elif kind == "hw":
        fill, stroke = HW["fill"], HW["stroke"]
    else:
        fill, stroke = "#ffffff", colours["row_stroke"]
    out = [rect(x, y, w, ROW_H, fill, stroke, rx=6, sw=2 if kind != "tcp" else 3)]
    out.append(text(x + w / 2, y + 23, title, size=15, weight="bold"))
    out.append(text(x + w / 2, y + 42, sub, size=12, fill=SUB))
    return out


def column(x, header, header_sub, rows, colours):
    """rows: list top-down of (title, sub, kind) or a list of two such tuples (split row)."""
    out = [rect(x, BOX_Y, BOX_W, BOX_H, colours["box_fill"], colours["box_stroke"], rx=12, sw=3)]
    out.append(text(x + BOX_W / 2, BOX_Y + 32, header, size=20, weight="bold", fill=colours["title"]))
    out.append(text(x + BOX_W / 2, BOX_Y + 54, header_sub, size=13, fill=SUB, style="italic"))
    n = len(rows)
    rw = BOX_W - 2 * INSET
    ys = []
    for i, r in enumerate(rows):
        y = BOTTOM_ROW_Y - (n - 1 - i) * (ROW_H + ROW_GAP)
        ys.append(y)
        if isinstance(r, list):
            half = (rw - ROW_GAP) / 2
            out += row(x + INSET, y, half, *r[0], colours)
            out += row(x + INSET + half + ROW_GAP, y, half, *r[1], colours)
        else:
            out += row(x + INSET, y, rw, *r, colours)
    return out, ys


def cloud(cx, cy):
    # a simple cloud out of overlapping ellipses, outlined once by drawing it twice
    parts = [(cx - 85, cy + 8, 55, 32), (cx - 30, cy - 12, 60, 40), (cx + 35, cy - 6, 58, 36),
             (cx + 90, cy + 10, 48, 28), (cx, cy + 16, 120, 30)]
    out = []
    for (x, y, rx, ry) in parts:
        out.append(f'<ellipse cx="{x}" cy="{y}" rx="{rx}" ry="{ry}" fill="#9aa5b1" stroke="#9aa5b1" stroke-width="5"/>')
    for (x, y, rx, ry) in parts:
        out.append(f'<ellipse cx="{x}" cy="{y}" rx="{rx}" ry="{ry}" fill="#f4f6f8"/>')
    return out


def antenna(x, y_top, y_bottom):
    return [
        f'<line x1="{x}" y1="{y_bottom}" x2="{x}" y2="{y_top + 18}" stroke="#4a5563" stroke-width="3"/>',
        f'<path d="M {x - 14} {y_top} L {x + 14} {y_top} L {x} {y_top + 20} Z" fill="#4a5563"/>',
        f'<path d="M {x - 26} {y_top - 4} Q {x} {y_top - 26} {x + 26} {y_top - 4}" fill="none" stroke="#4a5563" stroke-width="2.5"/>',
        f'<path d="M {x - 38} {y_top - 8} Q {x} {y_top - 42} {x + 38} {y_top - 8}" fill="none" stroke="#4a5563" stroke-width="2.5"/>',
    ]


def spi_link(y_center, lines_label, mode_label):
    x1, x2 = LEFT_X + BOX_W - INSET, RIGHT_X + INSET
    out = []
    for k, dy in enumerate((-14, -5, 4, 13)):
        out.append(f'<line x1="{x1}" y1="{y_center + dy}" x2="{x2}" y2="{y_center + dy}" '
                   f'stroke="#6b7785" stroke-width="2.5"/>')
    return out


def legend(y):
    x = LEFT_X
    out = [rect(x, y - 13, 26, 18, TCP["fill"], TCP["stroke"], rx=3, sw=2.5),
           text(x + 36, y + 1, "TCP/IP stack", size=13, anchor="start"),
           rect(x + 170, y - 13, 26, 18, "#ffffff", STM["row_stroke"], rx=3, sw=2),
           text(x + 206, y + 1, "STM32 code", size=13, anchor="start"),
           rect(x + 320, y - 13, 26, 18, "#ffffff", ESP["row_stroke"], rx=3, sw=2),
           text(x + 356, y + 1, "ESP32 firmware", size=13, anchor="start"),
           rect(x + 490, y - 13, 26, 18, HW["fill"], HW["stroke"], rx=3, sw=2),
           text(x + 526, y + 1, "Hardware", size=13, anchor="start")]
    return out


def diagram(title, subtitle, left, right, link_text, network_text, note):
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
           f'<rect x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>',
           text(LEFT_X, 40, title, size=26, weight="bold", anchor="start"),
           text(LEFT_X, 66, subtitle, size=15, fill=SUB, anchor="start")]

    lcol, lys = column(LEFT_X, *left)
    rcol, rys = column(RIGHT_X, *right)
    out += lcol + rcol

    # antenna from the radio row (top row of the ESP column) up to the network cloud
    ant_x = RIGHT_X + BOX_W - 70
    out += cloud(RIGHT_X + 190, 140)
    out.append(text(RIGHT_X + 190, 136, network_text[0], size=14, weight="bold"))
    out.append(text(RIGHT_X + 190, 155, network_text[1], size=12, fill=SUB))
    out += antenna(ant_x, 132, rys[0])

    # SPI link between the two bottom rows
    yc = BOTTOM_ROW_Y + ROW_H / 2
    out += spi_link(yc, None, None)
    out.append(text(W / 2, BOX_Y + BOX_H + 26, link_text, size=13, weight="bold", fill="#3d4652"))
    out.append(text(W / 2, BOX_Y + BOX_H + 44, note, size=12, fill=SUB))
    out += legend(H - 16)
    out.append(text(W - 16, H - 14, "© STM32World", size=12, fill="#8a94a0", anchor="end"))
    out.append('</svg>')
    return "\n".join(out) + "\n"


at = diagram(
    "STM32 ESP32 WiFi: ESP-AT",
    "TCP/IP runs on the ESP32. The STM32 sends AT commands and gets socket data back.",
    ("STM32F407", "no RTOS · HAL superloop", [
        ("Application", "http_server.c · daytime.c", "app"),
        ("wifi_at.c", "Wi-Fi join · TCP server · links", "app"),
        ("at_client.c", "AT commands · replies · +IPD data", "app"),
        ("at_spi.c", "ESP-AT SPI protocol · IRQ + DMA", "app"),
        ("SPI1 + DMA2", "EXTI (handshake) · EN", "hw"),
    ], STM),
    ("ESP32-C3", "ESP-AT v5.0.1.0", [
        ("Radio", "2.4 GHz", "hw"),
        ("Wi-Fi driver", "802.11 MAC · WPA2 · station", "esp"),
        ("TCP/IP stack (lwIP)", "TCP · UDP · IP · DHCP · DNS", "tcp"),
        ("ESP-AT", "AT command set · sockets · server", "esp"),
        ("SPI slave", "half duplex · mode 0", "esp"),
    ], ESP),
    "SPI mode 0 · 10.5 MHz · SCK MOSI MISO CS + handshake + EN",
    ("Wi-Fi network", "access point · Internet · browsers"),
    "Over SPI: AT command text, replies and socket data",
)

hosted = diagram(
    "STM32 ESP32 WiFi: ESP-Hosted",
    "TCP/IP runs on the STM32 (lwIP). The ESP32 is a Wi-Fi network interface.",
    ("STM32F407", "no RTOS · HAL superloop", [
        ("Application", "http_server.c · daytime.c", "app"),
        ("TCP/IP stack (lwIP 2.2.1)", "TCP · UDP · IP · DHCP · DNS · ARP", "tcp"),
        [("wifi_netif.c", "Ethernet frames", "app"), ("wifi_sta / esp_rpc", "Wi-Fi control (RPC)", "app")],
        ("esp_host.c", "frames: STA data · RPC · events", "app"),
        ("esp_spi.c", "1600 byte frames · IRQ + DMA", "app"),
        ("SPI1 + DMA2", "TIM7 · EXTI (handshake, data ready) · EN", "hw"),
    ], STM),
    ("ESP32-C3", "ESP-Hosted v3.1.0 · no TCP/IP in the data path", [
        ("Radio", "2.4 GHz", "hw"),
        ("Wi-Fi driver", "802.11 MAC · WPA2 · station", "esp"),
        [("Data path", "frames ↔ Wi-Fi", "esp"), ("Control", "RPC → esp_wifi API", "esp")],
        ("ESP-Hosted core", "frame mux · init event", "esp"),
        ("SPI slave", "full duplex · mode 3", "esp"),
    ], ESP),
    "SPI mode 3 · 10.5 MHz · SCK MOSI MISO CS + handshake + data ready + EN",
    ("Wi-Fi network", "access point · Internet · browsers"),
    "Over SPI: Ethernet frames, RPC messages and events in 1600 byte frames",
)

here = os.path.dirname(os.path.abspath(__file__))
for name, svg in (("esp_at_architecture.svg", at),
                  ("esp_hosted_architecture.svg", hosted)):
    with open(os.path.join(here, name), "w") as f:
        f.write(svg)
    print("wrote", name, len(svg), "bytes")
