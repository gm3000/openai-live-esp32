// SPDX-License-Identifier: Apache-2.0
// Included inside alpha_vision's private namespace. The tool worker owns
// the IDs; only the vision worker touches the paired transport.
char home_id[65], home_turn[129];
std::atomic<uint32_t> input_at{};
struct HomeRequest {
    std::mutex lock;
    unsigned sequence{}, queued{}, completed{}; uint32_t speech{};
    char payload[lan::Frame]{};
    bool ok{};
} home;

bool home_waiting() {
    std::lock_guard<std::mutex> guard(home.lock);
    return home.queued!=0;
}

bool home_exchange(Exchange &e) {
    unsigned ticket;
    {
        std::lock_guard<std::mutex> guard(home.lock);
        ticket=home.queued;
        if (!ticket) return true;
        home.queued=0; // A transport failure never replays a mutation.
        if (!live || !face::chat_active || input_at!=home.speech) return true;
        memcpy(e.plain,home.payload,lan::Frame);
        memset(home.payload,0,sizeof home.payload);
    }
    e.deadline=ms()+950;
    if (sc_seal(e.channel,lan::Event,e.plain,lan::Frame,e.wire)!=lan::Max ||
        !e.transfer(true,lan::Max) || !e.transfer(false,lan::Max) ||
        sc_open_packet(e.channel,e.wire,lan::Max,e.plain)!=lan::Event ||
        memcmp(e.plain,"R763",4) || e.plain[lan::Frame-1]) return false;
    std::lock_guard<std::mutex> guard(home.lock);
    if (ticket==home.sequence) {
        home.ok=e.plain[4]==1;
        memcpy(home.payload,e.plain+5,lan::Frame-5);
        home.completed=ticket;
    }
    return true;
}

esp_err_t home_request(const char *args,char *out,size_t cap,bool (*cancel)(void *),void *token) {
    snprintf(out,cap,"Unconfirmed. Do not retry or claim success.");
    uint32_t at=input_at.load();
    if (!live || !face::chat_active || !at || uint32_t(ms())-at>25000 ||
        !cancel || cancel(token) || !*home_id || !*home_turn || strlen(args)>512)
        return ESP_ERR_INVALID_STATE;
    unsigned ticket;
    {
        std::lock_guard<std::mutex> guard(home.lock);
        ticket=home.queued=++home.sequence; home.speech=at;
        memset(home.payload,0,sizeof home.payload);
        memcpy(home.payload,"H763",4);
        memcpy(home.payload+4,home_id,strlen(home_id));
        memcpy(home.payload+69,home_turn,strlen(home_turn));
        memcpy(home.payload+198,args,strlen(args));
    }
    const auto until=ms()+2400;
    while (ms()<until && !cancel(token) && face::chat_active && input_at==at) {
        {
            std::lock_guard<std::mutex> guard(home.lock);
            if (home.completed==ticket) {
                bool fits=strlen(home.payload)<cap;
                if (fits) memcpy(out,home.payload,strlen(home.payload)+1);
                memset(home.payload,0,sizeof home.payload);
                return fits && home.ok ? ESP_OK : ESP_FAIL;
            }
        }
        vTaskDelay(pdMS_TO_TICKS(15));
    }
    std::lock_guard<std::mutex> guard(home.lock);
    home.queued=0;
    ++home.sequence;
    memset(home.payload,0,sizeof home.payload);
    return ESP_ERR_TIMEOUT;
}
