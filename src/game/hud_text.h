#pragma once

#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <iterator>
#include <string_view>

#include "common/hud.h"

// The game's marked-up dialogue text -> what the modern HUD shows. Apart from the game's memory, so
// tools/test_hud_text.py can compile it alone.
namespace hud {

// one UTF-16 code unit appended as UTF-8; the game's strings are Latin text plus punctuation
inline void AppendUtf8(char* out, int& n, int cap, uint32_t c) {
    if (c < 0x80 && n + 1 < cap) {
        out[n++] = char(c);
    } else if (c < 0x800 && n + 2 < cap) {
        out[n++] = char(0xC0 | (c >> 6));
        out[n++] = char(0x80 | (c & 0x3F));
    } else if (n + 3 < cap) {
        out[n++] = char(0xE0 | (c >> 12));
        out[n++] = char(0x80 | ((c >> 6) & 0x3F));
        out[n++] = char(0x80 | (c & 0x3F));
    }
}

// The tags that only move or light the letters after them: every tag that default.xbe compares a text
// with (0x002BD414 to 0x002BD530), without COLOR and BUTTON.
inline bool IsEffect(const char* tag) {
    static constexpr const char* kEffects[] = {
        "REVEAL_",   "TIPSY",  "BULGE_",  "SEARCHLIGHT_", "OUTLINE_", "WAVE_", "RUMBLE_",
        "PARTICLE_", "BLINK_", "ROTATE_", "ROCK_",        "PULSE_",   "FONT_",
    };
    for (const char* effect : kEffects)
        if (!std::strncmp(tag, effect, std::strlen(effect))) return true;
    return false;
}

// BUTTON_nn, nn in hex -> the name of the button whose picture the game draws there, or null. The
// pictures are in the order in which sub_0012DDE0 fills its table for the Xbox: 0 is the CRC-32 of
// BUTTON_XBX_A, 2 that of CNTR_XBX_LANL.
inline const char* ButtonName(const char* tag) {
    static constexpr const char* kButtons[] = {
        "A",     "B", "Left Stick", "D-pad", "Right Stick", "START", "X", "Y", "White", "White",
        "Black", "L", "R",          "X",     "Y",           "X",     "Y", "X", "Y",     "X",
    };
    if (std::strncmp(tag, "BUTTON_", 7) != 0 || std::strlen(tag) != 9) return nullptr;
    const unsigned long number = std::strtoul(tag + 7, nullptr, 16);
    return number < std::size(kButtons) ? kButtons[number] : nullptr;
}

// UTF-8 in buf, with a button as [A], an unknown tag as its own text in brackets, and
// <COLOR_...> runs recorded as spans when asked for
inline void ParseText(std::u16string_view text, char* buf, int cap, Span* spans, int* span_count) {
    int n = 0;
    uint32_t colour = 0;
    int span_start = -1;
    for (size_t i = 0; i < text.size() && n + 4 < cap; i++) {
        const uint32_t c = text[i];
        if (c == '<') {
            char tag[32];
            uint32_t t = 0;
            for (i++; i < text.size() && t + 1 < sizeof tag; i++) {
                const uint32_t tc = text[i];
                if (tc == '>') break;
                tag[t++] = char(tc < 0x80 ? tc : '?');
            }
            tag[t] = '\0';
            if (IsEffect(tag)) continue;
            if (std::strncmp(tag, "COLOR_", 6) != 0) {
                const char* button = ButtonName(tag);
                AppendUtf8(buf, n, cap, '[');
                for (const char* p = button ? button : tag; *p; p++) AppendUtf8(buf, n, cap, uint32_t(*p));
                AppendUtf8(buf, n, cap, ']');
                continue;
            }
            const uint32_t argb = uint32_t(std::strtoul(tag + 6, nullptr, 16));
            const uint32_t rgb = argb & 0xFFFFFFu;
            // close the run that was open, if any
            if (spans && span_count && span_start >= 0 && *span_count < 16) {
                spans[*span_count].start = uint16_t(span_start);
                spans[*span_count].length = uint16_t(n - span_start);
                spans[*span_count].colour = colour;
                (*span_count)++;
            }
            span_start = -1;
            // white is the body colour: treat it as "no span" rather than a run of default text
            colour = (rgb == 0xFFFFFFu) ? 0u : rgb;
            if (colour) span_start = n;
            continue;
        }
        if (c == '\r') continue;
        AppendUtf8(buf, n, cap, c);
    }
    if (spans && span_count && span_start >= 0 && *span_count < 16) {
        spans[*span_count].start = uint16_t(span_start);
        spans[*span_count].length = uint16_t(n - span_start);
        spans[*span_count].colour = colour;
        (*span_count)++;
    }
    buf[n] = '\0';
}

}  // namespace hud
