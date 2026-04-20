# WebRTC STT TTS Voice Assistant Module

## 1. Proje özeti

Bu modül, tarayıcı veya mobil webview mikrofonundan gelen sesi WebRTC ile FastAPI sunucusuna canlı taşır. Sunucu gelen PCM frame'lerini VAD ile izler, konuşma sırasında partial transcript üretir, kullanıcı sustuğunda aktif utterance'ı finalize eder, final transcript'i Ollama'ya gönderir ve cevabı streaming olarak kullanıcıya geri yollar.

Temel akış:

1. Browser mikrofon sesi WebRTC audio track ile backend'e akar.
2. Backend `webrtcvad` ile speech/silence durumunu takip eder.
3. Rolling buffer üzerinden belirli aralıklarla partial STT çalışır.
4. Silence threshold aşılınca final STT çalışır.
5. Ollama cevabı token/chunk olarak stream edilir.
6. Cümle veya phrase bazlı parçalar Piper TTS'e gönderilir.
7. TTS sesi WebRTC outgoing audio track ile kullanıcıya döner.
8. JSON event'leri WebRTC data channel üzerinden UI'ye akar.

Çözdüğü problem: batch request-response yerine canlı konuşma hissi veren, stream-first bir voice assistant altyapısı sağlar.

## 2. Mimari özet

Sistem dört katmana ayrılır:

- `domain`: `VoiceSession`, `AudioFrame`, `Utterance`, transcript ve event modelleri.
- `application`: session lifecycle, VAD kararları, STT/LLM/TTS orchestration, cancellation.
- `infrastructure`: aiortc, webrtcvad, whisper.cpp, Ollama, Piper, temp storage adapter'ları.
- `presentation`: FastAPI endpoint'leri ve demo sayfası.

WebRTC tarafında seçilen model:

- Ses girişi: WebRTC audio track.
- TTS ses çıkışı: WebRTC audio track.
- Transcript, LLM token, state ve debug event'leri: WebRTC data channel.

Bu hibrit model junior geliştirici için WebSocket + WebRTC karmaşasını azaltır, audio latency'yi düşük tutar ve event debugging'i kolaylaştırır.

## 3. Kullanılan teknolojiler

- Python 3.11+
- FastAPI
- aiortc
- webrtcvad
- whisper.cpp
- Ollama
- Piper TTS
- pydantic / pydantic-settings
- Docker / docker-compose
- pytest

## 4. Proje yapısı

```text
src/
  app/
    domain/              # Saf iş modelleri ve enum'lar
    application/         # Use case orchestration ve port tanımları
    infrastructure/      # Dış sistem adapter'ları
    presentation/        # FastAPI route ve HTTP schema'ları
    main.py              # Dependency wiring ve ASGI app
frontend_demo/           # Basit WebRTC demo client
tests/                   # Application-level pytest testleri
Dockerfile               # App image build
docker-compose.yml       # App + Ollama stack
docker-compose.override.yml
.env.example             # Varsayılan çalıştırma ayarları
```

## 5. Çalıştırma adımları

İlk çalıştırma:

```bash
docker compose up --build
```

Servisler:

- App: `http://localhost:8000`
- Demo page: `http://localhost:8000/demo/index.html`
- Ollama: `http://localhost:11434`

Varsayılan `.env.example`, STT ve TTS için mock modunu açık tutar. Bu sayede büyük model dosyaları olmadan WebRTC, VAD, event stream ve LLM akışı test edilebilir.

Compose varsayılan olarak `.env.example` okur. Kendi `.env` dosyanızı hazırlarsanız `.env.example` üstüne override edilir:

```bash
cp .env.example .env
```

Gerçek whisper.cpp ve Piper kullanmak için model dosyalarını compose volume'larına koyup şunları değiştirin:

```env
MOCK_STT=false
MOCK_TTS=false
WHISPER_MODEL_PATH=/models/whisper/ggml-small.bin
WHISPER_LANGUAGE=tr
PIPER_MODEL_PATH=/models/piper/tr_TR-dfki-medium.onnx
PIPER_CONFIG_PATH=/models/piper/tr_TR-dfki-medium.onnx.json
```

Ollama modelini ilk kez çekmek için:

```bash
docker compose exec ollama ollama pull llama3.2:3b
```

## 6. Kullanım akışı

1. Demo sayfasını açın.
2. `Connect` düğmesine basın ve mikrofon izni verin.
3. Konuşurken `partial_transcript` event'leri UI'de güncellenir.
4. Sustuktan sonra `final_transcript` oluşur.
5. Ollama yanıtı `llm_chunk` event'leriyle canlı yazılır.
6. TTS chunk'ları hazır oldukça WebRTC audio track üzerinden çalınır.
7. Stop düğmesi aktif konuşma turunu finalize eder; bağlantıyı kapatmaz.

## 7. API / endpoint özeti

| Endpoint | Açıklama |
| --- | --- |
| `GET /health` | Basit sağlık kontrolü |
| `GET /metrics` | Aktif session sayısı |
| `POST /webrtc/offer` | Browser SDP offer alır, SDP answer döner |
| `GET /sessions/{id}` | Session state debug bilgisi |
| `POST /sessions/{id}/interrupt` | Aktif reply/TTS işlerini iptal eder |
| `POST /sessions/{id}/close` | Session kaynaklarını kapatır |

## 8. Event modeli

Tüm event'ler aynı envelope ile gönderilir:

```json
{
  "event_type": "partial_transcript",
  "session_id": "uuid",
  "sequence_no": 12,
  "timestamp": "2026-04-17T12:00:00Z",
  "payload": {}
}
```

| Event | Açıklama |
| --- | --- |
| `session_created` | Session oluşturuldu |
| `session_ready` | WebRTC bağlantısı hazır |
| `session_state_changed` | Session lifecycle state değişti |
| `vad_speech_started` | Konuşma başlangıcı algılandı |
| `vad_speech_ended` | Silence threshold ile utterance bitti |
| `partial_transcript` | Rolling buffer üzerinden near-real-time transcript |
| `final_transcript` | Final utterance transcript |
| `llm_chunk` | Ollama streaming text parçası |
| `llm_completed` | LLM cevabı tamamlandı |
| `tts_chunk_ready` | Piper TTS chunk hazır |
| `interruption_ack` | İptal isteği işlendi |
| `session_closed` | Session kapandı |
| `error` | Hata payload'ı |

## 9. Konfigürasyon

| Değişken | Varsayılan | Açıklama |
| --- | --- | --- |
| `APP_PORT` | `8000` | FastAPI portu |
| `OLLAMA_BASE_URL` | `http://ollama:11434` | Ollama servis adresi |
| `OLLAMA_MODEL` | `llama3.2:3b` | Kullanılacak LLM modeli |
| `WHISPER_MODEL_PATH` | `/models/whisper/ggml-small.bin` | whisper.cpp multilingual model path |
| `PIPER_MODEL_PATH` | `/models/piper/tr_TR-dfki-medium.onnx` | Piper Türkçe model path |
| `AUDIO_SAMPLE_RATE` | `16000` | VAD/STT için PCM sample rate |
| `AUDIO_FRAME_DURATION_MS` | `20` | VAD frame süresi |
| `VAD_MODE` | `2` | webrtcvad agresiflik seviyesi |
| `SILENCE_TIMEOUT_MS` | `5000` | Konuşmayı finalize eden sessizlik |
| `MIN_SPEECH_MS` | `300` | False positive koruması |
| `MAX_UTTERANCE_SECONDS` | `20` | Tek utterance üst sınırı |
| `PARTIAL_TRANSCRIPTION_INTERVAL_MS` | `800` | Partial STT çalışma aralığı |
| `PRE_SPEECH_PADDING_MS` | `300` | İlk heceleri koruyan padding |
| `MOCK_STT` | `false` | Model olmadan demo için mock STT |
| `MOCK_TTS` | `false` | Model olmadan demo için mock TTS |
| `MOCK_LLM` | `false` | Ollama yerine fake LLM stream |

## 10. Testler

Lokal Python ortamında:

```bash
pip install -e ".[dev]"
pytest
```

Docker içinde:

```bash
docker compose run --rm app pytest
```

Test kapsamı:

- VAD silence detection ve false positive davranışı
- Partial transcript scheduling
- Session state transition
- Interruption cancellation
- Invalid audio frame handling
- Ollama stream orchestration
- Event ordering
- Cleanup

## 11. Bilinen kısıtlar

- Partial STT gerçek streaming decoder değil; rolling buffer üzerinden near-real-time whisper.cpp çağrısıdır.
- Piper TTS gerçek audio streaming yerine phrase bazlı düşük gecikmeli WAV chunk üretir.
- Session repository in-memory'dir; çoklu replica için sticky session veya Redis gerekir.
- Coturn compose'a eklenmedi; mobil operatör/NAT senaryolarında TURN gerekir.
- Browser tarafında production-grade reconnect, device switching ve ICE server config yoktur.
- Ollama model pull işlemi otomatik yapılmaz; model operasyonu bilinçli olarak dışarıda bırakıldı.

## 12. Geliştirme notları

Önce şu dosyaları okuyun:

1. `src/app/domain/session.py`
2. `src/app/application/session_service.py`
3. `src/app/infrastructure/webrtc.py`
4. `src/app/infrastructure/stt_whisper.py`
5. `src/app/infrastructure/tts_piper.py`
6. `frontend_demo/app.js`

MVP'de gerçekten stream olan parçalar:

- WebRTC audio input/output
- WebRTC data channel event stream
- Ollama response stream

Near-real-time olan parçalar:

- Partial STT rolling buffer ile periyodik çalışır.
- TTS phrase bazlı chunk üretir.

Sonraki faz için doğru geliştirmeler:

- Dedicated STT worker pool
- Incremental STT engine veya whisper streaming alternatifi
- TURN server (`coturn`)
- Redis-backed session/event state
- Prometheus metrics
- Backpressure ve per-session rate limit
- Model warmup ve readiness endpoint'leri

## Troubleshooting

## Gercek Whisper + Piper Docker kurulumu

Compose artik STT ve TTS icin mock modda baslamaz. Ilk calistirmada `models-init` servisi su dosyalari Docker named volume'larina indirir:

| Dosya | Container path |
| --- | --- |
| Whisper multilingual small | `/models/whisper/ggml-small.bin` |
| Piper Turkish DFKI medium voice | `/models/piper/tr_TR-dfki-medium.onnx` |
| Piper Turkish voice config | `/models/piper/tr_TR-dfki-medium.onnx.json` |

Gercek akis:

1. Mikrofon sesi WebRTC ile app container'a gelir.
2. VAD konusma bittigini algilayinca final utterance olusur.
3. `whisper-cli` final WAV dosyasini gercek metne cevirir.
4. Metin Ollama'ya streaming olarak gider.
5. Ollama chunk'lari UI'ye yazilir.
6. Phrase bazli metin parcalari Piper'a gider.
7. Piper WAV chunk'lari WebRTC audio track uzerinden calar.

Ilk kurulum komutu:

```bash
docker compose up --build
```

Model indirmeyi tek basina test etmek icin:

```bash
docker compose run --rm models-init
```

Model dosyalarini kontrol etmek icin:

```bash
docker compose run --rm app ls -lh /models/whisper /models/piper
```

Ollama cevap vermiyorsa:

```bash
docker compose logs ollama
docker compose exec ollama ollama list
docker compose exec ollama ollama pull llama3.2:3b
```

Mikrofon izni gelmiyorsa:

- `localhost` veya HTTPS üzerinden açtığınızdan emin olun.
- Browser console loglarını kontrol edin.

STT/TTS gerçek model modunda hata veriyorsa:

- `MOCK_STT=false` ve `MOCK_TTS=false` değerlerini kontrol edin.
- Model dosyalarının volume içinde gerçekten bulunduğunu doğrulayın.
- `WHISPER_MODEL_PATH` ve `PIPER_MODEL_PATH` path'lerinin container içi path olduğunu unutmayın.

<!-- Junior note: README should explain the working path first, production hardening second. -->
