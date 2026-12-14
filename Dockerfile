# Include Python
FROM pytorch/pytorch:2.7.1-cuda12.8-cudnn9-runtime

# Define your working directory
WORKDIR /

# Configure LD_LIBRARY_PATH
ENV LD_LIBRARY_PATH="/opt/conda/lib/python3.11/site-packages/nvidia/cudnn/lib:/opt/conda/lib/python3.11/site-packages/nvidia/cublas/lib"

# Install relevant packages 
RUN apt update
RUN apt install -y ffmpeg

# Install python packages
RUN pip3 install ivrit[all]==0.2.9 torch==2.7.1 torchaudio==2.7.1 torchvision==0.22.1 huggingface-hub==0.36.0 runpod

# CTranslate2 4.9.3 with Whisper's timestamp rules on the GPU (OpenNMT/CTranslate2#2231):
# the same output, decoding with timestamps about 25% faster. Replaces PyPI's 4.9.3.
RUN pip3 install --no-deps "https://github.com/ivrit-ai/CTranslate2/releases/download/v4.9.3-ivrit1/ctranslate2-4.9.3%2Bivrit1-cp311-cp311-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl" \
 && python3 -c 'import ctranslate2; assert ctranslate2.__version__ == "4.9.3+ivrit1", ctranslate2.__version__'

RUN python3 -c 'import faster_whisper; m = faster_whisper.WhisperModel("ivrit-ai/whisper-large-v3-turbo-ct2")'
RUN python3 -c 'import faster_whisper; m = faster_whisper.WhisperModel("ivrit-ai/yi-whisper-large-v3-turbo-ct2")'
RUN python3 -c 'import faster_whisper; m = faster_whisper.WhisperModel("large-v3-turbo")'
RUN python3 -c 'import pyannote.audio; import torch; from pyannote.audio.core.task import Problem, Resolution, Specifications; torch.serialization.add_safe_globals([Problem, Resolution, Specifications, torch.torch_version.TorchVersion]); p = pyannote.audio.Pipeline.from_pretrained("ivrit-ai/pyannote-speaker-diarization-3.1")'
RUN python3 -c 'from speechbrain.inference.speaker import EncoderClassifier; EncoderClassifier.from_hparams(source="speechbrain/spkrec-ecapa-voxceleb")'

# Add your file
ADD infer.py .

# Call your file when your container starts
CMD [ "python", "-u", "/infer.py" ]

