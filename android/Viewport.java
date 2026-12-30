package dev.deskpilot.remote;

final class Viewport {
    float zoom = 1, x, y, scale;
    int width, height, imageW, imageH;

    void layout(int w, int h, int iw, int ih) {
        if (w <= 0 || h <= 0 || iw <= 0 || ih <= 0) return;
        if (width == w && height == h && imageW == iw && imageH == ih) return;
        float u = scale == 0 ? .5f : (width / 2f - x) / (imageW * scale);
        float v = scale == 0 ? .5f : (height / 2f - y) / (imageH * scale);
        width = w;
        height = h;
        imageW = iw;
        imageH = ih;
        scale = zoom * Math.min((float) w / iw, (float) h / ih);
        move(w / 2f - u * iw * scale, h / 2f - v * ih * scale);
    }

    void zoomAt(float factor, float fx, float fy) {
        if (scale == 0) return;
        float next = Math.max(1, Math.min(6, zoom * factor));
        float ratio = next / zoom;
        zoom = next;
        scale *= ratio;
        move(fx + (x - fx) * ratio, fy + (y - fy) * ratio);
    }

    void move(float left, float top) {
        x = clamp(left, width - imageW * scale);
        y = clamp(top, height - imageH * scale);
    }

    private float clamp(float offset, float gap) {
        return gap >= 0 ? gap / 2 : Math.max(gap, Math.min(0, offset));
    }

    boolean contains(float px, float py) {
        return scale > 0 && px >= x && py >= y && px <= x + imageW * scale && py <= y + imageH * scale;
    }

    String pointer(String op, float px, float py) {
        if (scale == 0) return null;
        float u = (px - x) / (imageW * scale), v = (py - y) / (imageH * scale);
        if (!(u >= 0 && u <= 1 && v >= 0 && v <= 1)) return null;
        return "{\"op\":\"" + op + "\",\"x\":" + u + ",\"y\":" + v + "}";
    }
}
