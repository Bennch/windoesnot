#version 440
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float darkBar;
};
layout(binding = 1) uniform sampler2D source;

void main() {
    float weight = 0.0;
    float brightness = 0.0;
    for (int y = 0; y < 8; ++y) {
        for (int x = 0; x < 8; ++x) {
            vec4 pixel = texture(source, (vec2(x, y) + 0.5) / 8.0);
            weight += pixel.a;
            // Qt textures contain premultiplied colors, so RGB is already alpha-weighted.
            brightness += dot(pixel.rgb, vec3(0.2126, 0.7152, 0.0722));
        }
    }
    float luminance = weight > 0.0 ? brightness / weight : 0.5;
    float amount = 0.0;
    if (weight / 64.0 >= 0.04) {
        if (darkBar > 0.5 && luminance < 0.30)
            amount = min(0.80, (0.58 - luminance) * 1.5);
        else if (darkBar <= 0.5 && luminance > 0.80)
            amount = -min(0.80, (luminance - 0.45) * 1.4);
    }
    vec4 color = texture(source, qt_TexCoord0);
    if (amount > 0.0)
        color.rgb = mix(color.rgb, vec3(color.a), amount);
    else
        color.rgb *= 1.0 + amount;
    fragColor = color * qt_Opacity;
}
