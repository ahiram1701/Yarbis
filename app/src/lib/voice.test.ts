import { describe, expect, it } from "vitest";
import { SpeechDetector, cleanForSpeech, encodeWav, looksUnfinished, resample, splitSentences, yesOrNo } from "./voice";

describe("voz", () => {
  it("quita el Markdown, el codigo y las citas antes de leer", () => {
    const md = "## Hola\n**Esto** es `importante` [1].\n```py\nprint(1)\n```\n- uno\n- [dos](https://x.y)";
    expect(cleanForSpeech(md)).toBe("Hola Esto es importante. uno dos");
    expect(cleanForSpeech("mira https://ejemplo.com/a?b=1 ya")).toBe("mira el enlace ya");
  });

  it("corta en frases completas mientras llega el texto", () => {
    let { ready, rest } = splitSentences("Hola, ¿qué tal estás hoy? Te cuento algo intere");
    expect(ready).toEqual(["Hola, ¿qué tal estás hoy?"]);
    expect(rest).toBe("Te cuento algo intere");
    ({ ready, rest } = splitSentences(rest + "sante sobre el clima.", true));
    expect(ready).toEqual(["Te cuento algo interesante sobre el clima."]);
    expect(rest).toBe("");
  });

  it("junta las frases muy cortas con la siguiente", () => {
    const { ready } = splitSentences("Vale. Ahora mismo lo miro y te digo. ", false);
    expect(ready).toEqual(["Vale. Ahora mismo lo miro y te digo."]);
  });

  it("entiende si y no para responder permisos", () => {
    expect(yesOrNo("Sí, adelante")).toBe(true);
    expect(yesOrNo("vale")).toBe(true);
    expect(yesOrNo("No, mejor no.")).toBe(false);
    expect(yesOrNo("¿qué archivo es?")).toBeNull();
  });

  it("genera un WAV de 16 bits valido", async () => {
    const wav = encodeWav(new Float32Array([0, 0.5, -0.5, 1]), 16000);
    const bytes = new DataView(await wav.arrayBuffer());
    expect(bytes.byteLength).toBe(44 + 8);
    expect(String.fromCharCode(bytes.getUint8(0), bytes.getUint8(1), bytes.getUint8(2), bytes.getUint8(3))).toBe("RIFF");
    expect(bytes.getUint32(24, true)).toBe(16000);
    expect(bytes.getInt16(46, true)).toBe(16383);
    expect(bytes.getInt16(50, true)).toBe(32767);
  });

  it("remuestrea a 16 kHz", () => {
    expect(resample(new Float32Array(48000), 48000).length).toBe(16000);
  });

  it("detecta el inicio y el final de una frase", () => {
    const d = new SpeechDetector({ startMs: 100, endMs: 300, minLevel: 0.01 });
    const events: (string | null)[] = [];
    for (let i = 0; i < 10; i++) events.push(d.push(0.002, 50)); // ruido
    for (let i = 0; i < 6; i++) events.push(d.push(0.1, 50)); // voz
    for (let i = 0; i < 8; i++) events.push(d.push(0.002, 50)); // silencio
    expect(events.filter(Boolean)).toEqual(["start", "end"]);
    d.sensitivity = 20; // mientras habla Yarbis hace falta mas volumen
    expect([0, 1, 2, 3].map(() => d.push(0.1, 50)).filter(Boolean)).toEqual([]);
  });

  it("avisa cuando llevas un rato hablando (interrumpir), no con un golpe", () => {
    const d = new SpeechDetector({ startMs: 100, endMs: 300, minLevel: 0.01, holdMs: 400 });
    const tos = [...Array(5)].map(() => d.push(0.1, 50)).concat([...Array(8)].map(() => d.push(0.002, 50)));
    expect(tos.filter(Boolean)).toEqual(["start", "end"]);
    const voz = [...Array(12)].map(() => d.push(0.1, 50));
    expect(voz.filter(Boolean)).toEqual(["start", "hold"]);
  });

  it("no aprende el eco de Yarbis como ruido de fondo", () => {
    const d = new SpeechDetector({ startMs: 100, endMs: 300, minLevel: 0.01 });
    d.freezeNoise = true;
    for (let i = 0; i < 200; i++) d.push(0.009, 50); // eco bajo el umbral
    expect(d.noise).toBeCloseTo(0.004);
    expect([...Array(4)].map(() => d.push(0.03, 50)).filter(Boolean)).toEqual(["start"]);
  });

  it("al bajar de 48 a 16 kHz filtra las frecuencias altas", () => {
    // Un tono de 20 kHz no cabe en 16 kHz: debe quedar casi en silencio, no "doblado".
    const tone = Float32Array.from({ length: 4800 }, (_, i) => Math.sin((2 * Math.PI * 20000 * i) / 48000));
    const out = resample(tone, 48000);
    const peak = Math.max(...out.map(Math.abs));
    expect(peak).toBeLessThan(0.35);
    // Y la voz (500 Hz) pasa casi entera.
    const voice = resample(Float32Array.from({ length: 4800 }, (_, i) => Math.sin((2 * Math.PI * 500 * i) / 48000)), 48000);
    expect(Math.max(...voice.map(Math.abs))).toBeGreaterThan(0.9);
  });

  it("sabe cuando la frase se quedo a medias", () => {
    expect(looksUnfinished("quiero saber el clima y")).toBe(true);
    expect(looksUnfinished("pues, este")).toBe(true);
    expect(looksUnfinished("dime la hora,")).toBe(true);
    expect(looksUnfinished("¿qué hora es?")).toBe(false);
    expect(looksUnfinished("pon música relajante")).toBe(false);
  });

  it("empieza a hablar antes cortando la primera frase en una coma", () => {
    const text = "Claro, hoy en Madrid hace bastante calor por la tarde, así que lleva agua y";
    expect(splitSentences(text, false, 24, false).ready).toEqual([]);
    const { ready, rest } = splitSentences(text, false, 24, true);
    expect(ready).toEqual(["Claro, hoy en Madrid hace bastante calor por la tarde,"]);
    expect(rest).toBe("así que lleva agua y");
  });
});
