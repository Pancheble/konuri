#!/bin/sh
# 후보 엔진과 설정을 샘플마다 하나씩 차례로 돌린다(같이 돌리면 처리 시간과 메모리가 섞인다).
#
#     sh bench/asr/run.sh 자료폴더 샘플이름...
#
# 자료폴더/samples/이름.wav 를 읽어 자료폴더/runs/이름.설정.json 을 쓴다. 이미 있는 결과는 건너뛴다.
# 자료폴더/nouns.txt(고유명사, 한 줄에 하나)가 있으면 힌트를 준 설정도 돌린다.
# 자료폴더/vocals/이름.wav(vocals.py로 목소리만 뽑은 것)가 있으면 그것으로도 돌린다.
here=$(cd "$(dirname "$0")" && pwd)
data=$1
shift
mkdir -p "$data/runs"

run() { # 설정이름 엔진 모델 [옵션...]
  name=$1 engine=$2 model=$3
  shift 3
  for s in $samples; do
    out="$data/runs/$s.$name.json"
    [ -e "$out" ] || [ ! -e "$data/$dir/$s.wav" ] && continue
    printf '%s %s: ' "$s" "$name"
    uv run --no-project "$here/transcribe.py" --engine "$engine" --model "$model" "$@" \
      "$data/$dir/$s.wav" "$out" 2>&1 | tail -1 | cut -c1-60
  done
}

samples="$*"
dir=samples
large=mlx-community/whisper-large-v3-mlx
turbo=mlx-community/whisper-large-v3-turbo
for v in "" +vad; do
  opt=${v:+--vad}
  run "whisper-large-v3$v" mlx-whisper $large $opt
  run "whisper-turbo$v" mlx-whisper $turbo $opt
  run "qwen-1.7b$v" qwen Qwen/Qwen3-ASR-1.7B $opt
  run "qwen-0.6b$v" qwen Qwen/Qwen3-ASR-0.6B $opt
done
run whisper-large-v3+nocond mlx-whisper $large --no-condition
run whisper-turbo+nocond mlx-whisper $turbo --no-condition
run whisper-large-v3+hst2 mlx-whisper $large --silence-threshold 2
run whisper-turbo+hst2 mlx-whisper $turbo --silence-threshold 2
# 일본어가 섞인 곳을 보려고 언어를 한국어로 못 박지 않은 설정
run whisper-turbo+auto mlx-whisper $turbo --auto-language
run qwen-1.7b+auto qwen Qwen/Qwen3-ASR-1.7B --auto-language
# 말 덩어리마다 따로 돌리는 설정(앞 문맥을 안 물려받고 힌트는 덩어리마다 들어간다)
run whisper-large-v3+chunks mlx-whisper $large --chunks
run whisper-turbo+chunks mlx-whisper $turbo --chunks
run qwen-1.7b+chunks qwen Qwen/Qwen3-ASR-1.7B --chunks
run qwen-0.6b+chunks qwen Qwen/Qwen3-ASR-0.6B --chunks
# 말만 이어 붙여 30초씩 채운 덩어리(쉼은 버린다)
run whisper-turbo+packed mlx-whisper $turbo --packed
if [ -e "$data/nouns.txt" ]; then
  run whisper-large-v3+hints mlx-whisper $large --hints-file "$data/nouns.txt"
  run whisper-turbo+hints mlx-whisper $turbo --hints-file "$data/nouns.txt"
  run qwen-1.7b+hints qwen Qwen/Qwen3-ASR-1.7B --hints-file "$data/nouns.txt"
  run qwen-0.6b+hints qwen Qwen/Qwen3-ASR-0.6B --hints-file "$data/nouns.txt"
  run whisper-large-v3+chunks+hints mlx-whisper $large --chunks --hints-file "$data/nouns.txt"
  run whisper-turbo+chunks+hints mlx-whisper $turbo --chunks --hints-file "$data/nouns.txt"
fi
dir=vocals
for v in +vocals +vocals+vad; do
  opt=
  [ $v = +vocals+vad ] && opt=--vad
  run "whisper-large-v3$v" mlx-whisper $large $opt
  run "whisper-turbo$v" mlx-whisper $turbo $opt
  run "qwen-1.7b$v" qwen Qwen/Qwen3-ASR-1.7B $opt
  run "qwen-0.6b$v" qwen Qwen/Qwen3-ASR-0.6B $opt
done
dir=samples
# CPU로 도는 faster-whisper는 느려서 맨 뒤에 둔다(윈도우에서도 도는 길이다).
run faster-whisper-large-v3 faster-whisper Systran/faster-whisper-large-v3
run faster-whisper-large-v3+vad faster-whisper Systran/faster-whisper-large-v3 --vad
run faster-whisper-turbo faster-whisper large-v3-turbo
run faster-whisper-turbo+chunks faster-whisper large-v3-turbo --chunks
run faster-whisper-turbo+packed faster-whisper large-v3-turbo --packed
