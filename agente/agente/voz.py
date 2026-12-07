import base64
import io
import logging
import threading


class Transcritor:
    """Transcreve mensagens de voz do WhatsApp com o faster-whisper, local e na CPU."""

    def __init__(self, modelo="base", pasta="dados/whisper"):
        self.nome, self.pasta = modelo, pasta
        self.modelo = None
        self.trava = threading.Lock()

    def carregar(self):
        # na primeira vez baixa o modelo para dados/whisper; depois reaproveita
        with self.trava:
            if self.modelo is None:
                from faster_whisper import WhisperModel
                self.modelo = WhisperModel(self.nome, device="cpu", compute_type="int8", download_root=self.pasta)
                logging.info("whisper %s carregado", self.nome)
        return self.modelo

    def transcrever(self, audio):
        amostras = decodificar(base64.b64decode(audio["base64"]))
        segmentos, _ = self.carregar().transcribe(amostras, language="pt", beam_size=1, vad_filter=True)
        return " ".join(s.text.strip() for s in segmentos).strip()


def decodificar(dados):
    """ogg/opus do WhatsApp (ou qualquer formato do ffmpeg) -> float32 mono 16 kHz, o que o Whisper espera.

    Feito aqui porque o decode_audio do faster-whisper 1.2 usa um argumento que o PyAV 15+ removeu.
    """
    import av
    import numpy as np
    partes = []
    with av.open(io.BytesIO(dados)) as arquivo:
        conversor = av.AudioResampler(format="s16", layout="mono", rate=16000)
        for quadro in arquivo.decode(audio=0):
            partes += [q.to_ndarray() for q in conversor.resample(quadro)]
        partes += [q.to_ndarray() for q in conversor.resample(None)]
    if not partes:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(partes, axis=1).flatten().astype(np.float32) / 32768.0
