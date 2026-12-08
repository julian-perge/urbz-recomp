#include "common/launcher_skin.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <filesystem>
#include <functional>
#include <map>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include "core/log.h"

namespace launcher_skin {

namespace {

constexpr const char* kArchive = "DATA\\textures.arc";
constexpr int kLoadScreens = 11;
constexpr uint32_t kLargestSide = 2048;
constexpr size_t kPaletteBytes = 256 * 4;

using Bytes = std::vector<uint8_t>;

bool Fits(const Bytes& data, size_t at, size_t size) { return at <= data.size() && size <= data.size() - at; }

uint32_t Le32(const Bytes& data, size_t at) {
    return uint32_t(data[at]) | uint32_t(data[at + 1]) << 8 | uint32_t(data[at + 2]) << 16 | uint32_t(data[at + 3]) << 24;
}

uint16_t Le16(const Bytes& data, size_t at) { return uint16_t(data[at] | data[at + 1] << 8); }

bool EndOfName(const Bytes& data, size_t from, size_t& end) {
    auto zero = std::find(data.begin() + ptrdiff_t(std::min(from, data.size())), data.end(), uint8_t(0));
    if (zero == data.end()) return false;
    end = size_t(zero - data.begin());
    return true;
}

struct Entry {
    size_t offset = 0, size = 0;
};

std::map<std::string, Entry, std::less<>> Directory(const Bytes& arc) {
    std::map<std::string, Entry, std::less<>> entries;
    if (!Fits(arc, 0, 4)) return entries;
    size_t at = Le32(arc, 0);
    if (!Fits(arc, at, 4)) return entries;
    const uint32_t count = Le32(arc, at);
    at += 4;
    for (uint32_t i = 0; i < count; i++) {
        size_t end = 0;
        if (!Fits(arc, at, 12) || !EndOfName(arc, at + 12, end)) break;
        Entry entry{Le32(arc, at + 4), Le32(arc, at + 8)};
        if (Fits(arc, entry.offset, entry.size))
            entries.emplace(std::string(arc.begin() + ptrdiff_t(at + 12), arc.begin() + ptrdiff_t(end)), entry);
        at = end + 1 + 8;
    }
    return entries;
}

size_t SwizzledIndex(uint32_t x, uint32_t y, uint32_t width, uint32_t height) {
    size_t index = 0;
    int bit = 0;
    for (uint32_t mask = 1; mask < width || mask < height; mask <<= 1) {
        if (mask < width) index |= size_t((x & mask) != 0) << bit++;
        if (mask < height) index |= size_t((y & mask) != 0) << bit++;
    }
    return index;
}

bool Swizzled(const Bytes& data, size_t at, const uint8_t* palette, app::Picture& out) {
    const size_t count = size_t(out.width) * out.height, texel_bytes = palette ? 1 : 4;
    if (!Fits(data, at, count * texel_bytes)) return false;
    for (uint32_t y = 0; y < out.height; y++) {
        for (uint32_t x = 0; x < out.width; x++) {
            const size_t from = SwizzledIndex(x, y, out.width, out.height);
            if (from >= count) return false;
            const uint8_t* texel = data.data() + at + from * texel_bytes;
            std::memcpy(out.rgba.data() + (size_t(y) * out.width + x) * 4, palette ? palette + size_t(*texel) * 4 : texel, 4);
        }
    }
    return true;
}

void FlipRows(app::Picture& picture) {
    const size_t row = size_t(picture.width) * 4;
    for (uint32_t y = 0; y < picture.height / 2; y++)
        std::swap_ranges(picture.rgba.begin() + ptrdiff_t(y * row), picture.rgba.begin() + ptrdiff_t((y + 1) * row),
                         picture.rgba.begin() + ptrdiff_t((picture.height - 1 - y) * row));
}

bool Texture(const Bytes& arc, const Entry& entry, app::Picture& out) {
    constexpr size_t kNameAt = 12, kHeader = 32, kWidthAt = 16, kHeightAt = 18, kFormatAt = 24;
    constexpr uint8_t kRgba32 = 0x8c, kPalette8 = 0x8d;
    if (entry.size < kNameAt || std::memcmp(arc.data() + entry.offset, "TXFL", 4) != 0) return false;
    const Bytes file(arc.begin() + ptrdiff_t(entry.offset), arc.begin() + ptrdiff_t(entry.offset + entry.size));
    size_t at = 0;
    if (!EndOfName(file, kNameAt, at)) return false;
    at += 1;
    if (!Fits(file, at, kHeader)) return false;
    const uint8_t format = file[at + kFormatAt];
    out.width = Le16(file, at + kWidthAt);
    out.height = Le16(file, at + kHeightAt);
    if (!out.width || !out.height || out.width > kLargestSide || out.height > kLargestSide) return false;
    out.rgba.assign(size_t(out.width) * out.height * 4, 0);
    at += kHeader;
    bool decoded = false;
    if (format == kRgba32) decoded = Swizzled(file, at, nullptr, out);
    else if (format == kPalette8 && Fits(file, at, size_t(out.width) * out.height + kPaletteBytes))
        decoded = Swizzled(file, at, file.data() + file.size() - kPaletteBytes, out);
    if (decoded) FlipRows(out);
    return decoded;
}

struct Art {
    std::filesystem::path disc;
    std::map<std::string, app::Picture, std::less<>> pictures;
};

const Art& ArtOf(const app::DiscFiles& disc, bool read_again) {
    static Art art;
    static bool loaded = false;
    if (loaded && !read_again && art.disc == disc.Path()) return art;
    static const int load_screen = int(std::time(nullptr) / 86400 % kLoadScreens);
    const std::pair<std::string, std::string> wanted[] = {
        {"logo", "ui_logo256_english_light"},
        {"backdrop", "boot_screen"},
        {"hero", "house_load" + std::to_string(load_screen)},
        {"accent-piece", "ui_que_orange_drk"},
        {"tint-piece", "ui_que_blue_drk"},
        {"panel-piece", "title bg c"},
    };
    art = {disc.Path(), {}};
    loaded = true;
    Bytes arc;
    if (!disc.Read(kArchive, arc)) {
        LOGW("launcher skin: the disc has no %s", kArchive);
        return art;
    }
    const auto entries = Directory(arc);
    for (const auto& [name, texture] : wanted) {
        app::Picture picture;
        auto entry = entries.find(texture);
        if (entry != entries.end() && Texture(arc, entry->second, picture)) art.pictures.emplace(name, std::move(picture));
        else LOGW("launcher skin: %s has no picture %s that this build can read", kArchive, texture.c_str());
    }
    return art;
}

struct Colour {
    float r = 0, g = 0, b = 0;
};

Colour Mix(Colour a, Colour b, float t) { return {a.r + (b.r - a.r) * t, a.g + (b.g - a.g) * t, a.b + (b.b - a.b) * t}; }

float Luminance(Colour c) {
    auto linear = [](float v) { return v <= 0.04045f ? v / 12.92f : std::pow((v + 0.055f) / 1.055f, 2.4f); };
    return 0.2126f * linear(c.r) + 0.7152f * linear(c.g) + 0.0722f * linear(c.b);
}

std::string Hex(Colour c) {
    auto byte = [](float v) { return int(std::lround(std::clamp(v, 0.0f, 1.0f) * 255.0f)); };
    char text[8];
    std::snprintf(text, sizeof text, "#%02x%02x%02x", byte(c.r), byte(c.g), byte(c.b));
    return text;
}

Colour At(const app::Picture& picture, size_t index) {
    const uint8_t* p = picture.rgba.data() + index * 4;
    return {p[0] / 255.0f, p[1] / 255.0f, p[2] / 255.0f};
}

Colour RowsMean(const app::Picture& picture, float from, float to) {
    const uint32_t first = uint32_t(from * float(picture.height)), last = std::max(first + 1, uint32_t(to * float(picture.height)));
    Colour sum;
    size_t count = 0;
    for (uint32_t y = first; y < last && y < picture.height; y++) {
        for (uint32_t x = 0; x < picture.width; x++, count++) {
            const Colour c = At(picture, size_t(y) * picture.width + x);
            sum = {sum.r + c.r, sum.g + c.g, sum.b + c.b};
        }
    }
    if (!count) return sum;
    return {sum.r / float(count), sum.g / float(count), sum.b / float(count)};
}

bool VividMean(const app::Picture& picture, Colour& out) {
    constexpr float kLeastChroma = 0.3f, kBright = 0.92f;
    Colour sum;
    float weight_sum = 0;
    for (size_t i = 0; i < size_t(picture.width) * picture.height; i++) {
        if (picture.rgba[i * 4 + 3] < 200) continue;
        const Colour c = At(picture, i);
        const float chroma = std::max({c.r, c.g, c.b}) - std::min({c.r, c.g, c.b});
        if (chroma < kLeastChroma) continue;
        const float weight = chroma * chroma;
        sum = {sum.r + c.r * weight, sum.g + c.g * weight, sum.b + c.b * weight};
        weight_sum += weight;
    }
    if (weight_sum <= 0) return false;
    out = {sum.r / weight_sum, sum.g / weight_sum, sum.b / weight_sum};
    const float high = std::max({out.r, out.g, out.b});
    if (high < kBright) out = {out.r * kBright / high, out.g * kBright / high, out.b * kBright / high};
    return true;
}

void ReplaceAll(std::string& text, std::string_view what, std::string_view with) {
    for (size_t at = text.find(what); at != std::string::npos; at = text.find(what, at + with.size())) text.replace(at, what.size(), with);
}

}  // namespace

bool Picture(const char* name, const app::DiscFiles& disc, app::Picture& out) {
    const Art& art = ArtOf(disc, false);
    auto found = art.pictures.find(std::string_view(name));
    if (found == art.pictures.end()) return false;
    out = found->second;
    return true;
}

bool Style(const app::DiscFiles& disc, std::string& rcss) {
    const Art& art = ArtOf(disc, true);
    auto backdrop = art.pictures.find("backdrop"), accent_piece = art.pictures.find("accent-piece"),
         tint_piece = art.pictures.find("tint-piece"), panel_piece = art.pictures.find("panel-piece");
    if (backdrop == art.pictures.end() || accent_piece == art.pictures.end() || tint_piece == art.pictures.end() ||
        panel_piece == art.pictures.end() || !art.pictures.contains("logo") || !art.pictures.contains("hero"))
        return false;
    Colour accent, tint;
    if (!VividMean(accent_piece->second, accent) || !VividMean(tint_piece->second, tint)) return false;
    const Colour white{1, 1, 1};
    const Colour sky = RowsMean(backdrop->second, 0.0f, 0.1f), ground = RowsMean(backdrop->second, 0.9f, 1.0f);
    const Colour dark = Luminance(sky) < Luminance(ground) ? sky : ground;
    const std::pair<const char*, Colour> colours[] = {
        {"dark", dark},
        {"ink", Mix(dark, Colour{}, 0.55f)},
        {"panel", RowsMean(panel_piece->second, 0.25f, 0.75f)},
        {"accent-light", Mix(accent, white, 0.35f)},
        {"accent-deep", Mix(accent, Colour{}, 0.25f)},
        {"accent", accent},
        {"tint-light", Mix(tint, white, 0.35f)},
        {"tint-deep", Mix(tint, Colour{}, 0.45f)},
        {"tint", tint},
    };
    std::string log;
    for (const auto& [name, colour] : colours) {
        ReplaceAll(rcss, "$(" + std::string(name) + ")", Hex(colour));
        log += std::string(log.empty() ? "" : ", ") + name + " " + Hex(colour);
    }
    LOGR("launcher skin: colours from the disc: %s", log.c_str());
    return true;
}

}  // namespace launcher_skin
