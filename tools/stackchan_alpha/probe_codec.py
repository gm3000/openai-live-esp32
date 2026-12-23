"""Add Live dual input and an idle four-slot diagnostic to the isolated CoreS3 build."""
from pathlib import Path


def patch(root):
    main = Path(root) / 'xiaozhi-esp32/main'
    base = main / 'audio/audio_codec.h'
    core = main / 'boards/m5stack/core-s3/cores3_audio_codec.h'
    # Gain bits address analog MIC1/MIC2. The two DMA slots are 0 and 2.
    method = """    bool @method@() override {
        if (input_enabled_ || @output@ || input_sample_rate_ != 24000) return false;
        esp_codec_dev_sample_info_t fs = {};
        fs.bits_per_sample = 16;
        fs.channel = 4;
        fs.channel_mask = @mask@;
        fs.sample_rate = input_sample_rate_;
        if (esp_codec_dev_open(input_dev_, &fs) != ESP_CODEC_DEV_OK) {
            esp_codec_dev_close(input_dev_);
            return false;
        }
        const auto pair = ESP_CODEC_DEV_MAKE_CHANNEL_MASK(0) | ESP_CODEC_DEV_MAKE_CHANNEL_MASK(1);
        if (esp_codec_dev_set_in_channel_gain(input_dev_, pair, input_gain_) != ESP_CODEC_DEV_OK) {
            esp_codec_dev_close(input_dev_);
            return false;
        }
        AudioCodec::EnableInput(true);
        return true;
    }"""
    for name, mask, output in (
        ('EnableMicProbe', '0x0f', 'output_enabled_'),
        ('EnableLivePair', '0x05', '!output_enabled_'),
    ):
        implementation = (method.replace('@method@', name)
                          .replace('@output@', output).replace('@mask@', mask))
        for path, anchor, addition in (
            (base, '    virtual bool SetLiveVolume(int) { return false; }',
             '    virtual bool ' + name + '() { return false; }'),
            (core, '    virtual void EnableInput(bool enable) override;', implementation),
        ):
            text = path.read_text()
            if addition in text:
                continue
            if text.count(anchor) != 1 or name + '(' in text:
                raise RuntimeError(f'Unexpected codec in {path}')
            path.write_text(text.replace(anchor, anchor + '\n' + addition))


if __name__ == '__main__':
    patch(Path.cwd())
