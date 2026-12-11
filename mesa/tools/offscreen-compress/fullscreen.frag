#version 450
layout(location = 0) out vec4 outColor;

void main() {
    /* Uniform color so the color target is highly compressible. */
    outColor = vec4(0.25, 0.50, 0.75, 0.25);
}
