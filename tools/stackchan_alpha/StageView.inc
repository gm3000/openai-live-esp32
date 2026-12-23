// Included inside voice.cpp. All LVGL updates run on the render task.
namespace stage = stackchan::stage;
std::mutex stage_lock;
stage::Player player;
#include "DynamicView.inc"
lv_obj_t *sheet, *heading, *body, *meter, *fill;

// LVGL draw events run on the GUI thread. Never dereference the tool buffer here.
char digits[8]{};
void draw_digits(lv_event_t *e) {
    lv_area_t a;
    lv_obj_get_coords(sheet,&a);
    face::StatusPen pen{lv_event_get_layer(e),int(a.x1)+148,int(a.y1)+66,lv_color_hex(0xffeac5)};
    constexpr int masks[]={63,6,91,79,102,109,125,7,127,111};
    int x=-18*(int(strlen(digits))-1);
    for (const char *p=digits; *p; ++p,x+=36) {
        int m=*p=='-' ? 64 : masks[*p-'0'];
        if (m&1) pen.line(x-8,-23,x+8,-23,5);
        if (m&2) pen.line(x+12,-19,x+12,-4,5);
        if (m&4) pen.line(x+12,4,x+12,19,5);
        if (m&8) pen.line(x-8,23,x+8,23,5);
        if (m&16) pen.line(x-12,4,x-12,19,5);
        if (m&32) pen.line(x-12,-19,x-12,-4,5);
        if (m&64) pen.line(x-8,0,x+8,0,5);
    }
}

void init_stage(lv_obj_t *screen) {
    sheet=face::FaceDrawing::box(screen,296,104,0x132232);
    lv_obj_set_style_radius(sheet,16,0);
    lv_obj_set_pos(sheet,12,42);
    lv_obj_add_flag(sheet,LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_event_cb(sheet,draw_digits,LV_EVENT_DRAW_MAIN,nullptr);
    heading=label(sheet,&stackchan_zh,"",0x5be0be);
    body=label(sheet,&stackchan_zh,"",0xfff4e7);
    for (auto *l:{heading,body}) {
        lv_obj_set_width(l,276);
        lv_obj_set_style_text_align(l,LV_TEXT_ALIGN_CENTER,0);
    }
    lv_obj_set_pos(heading,10,9);
    lv_obj_set_pos(body,10,39);
    meter=face::FaceDrawing::box(sheet,252,7,0x35455c);
    lv_obj_set_pos(meter,22,84);
    fill=face::FaceDrawing::box(meter,252,7,0x54e3bd);
}

esp_err_t present(const char *args,char *out,size_t cap,bool (*cancelled)(void *),void *token) {
    if (!args) return ESP_ERR_INVALID_ARG;
    {
        std::unique_ptr<cJSON,decltype(&cJSON_Delete)> doc(cJSON_Parse(args),cJSON_Delete);
        auto op=cJSON_GetObjectItemCaseSensitive(doc.get(),"op");
        if (!cJSON_IsString(op)) return ESP_ERR_INVALID_ARG;
        if (strcmp(op->valuestring,"story") && strcmp(op->valuestring,"guess") && strcmp(op->valuestring,"try"))
            return app_request(args,out,cap,cancelled,token);
    }
    stage::Scene next;
    if (!stage::parse(args,next)) {
        snprintf(out,cap,"Invalid stage request. No change.");
        return ESP_ERR_INVALID_ARG;
    }
    std::lock_guard<std::mutex> lock(stage_lock);
    auto now=esp_timer_get_time()/1000;
    if (!face::chat_active || !cancelled || cancelled(token) ||
        (next.kind!=stage::Face && hybrid::countdown.read(now).total)) {
        snprintf(out,cap,"Stage unavailable: inactive, cancelled or timer active.");
        return ESP_ERR_INVALID_STATE;
    }
    if (!player.submit(next,now,face::gestures_enabled.load() && stackchan::behavior::listener_ready.load(),esp_random())) {
        snprintf(out,cap,"Invalid math question or no open question.");
        return ESP_ERR_INVALID_ARG;
    }
    if (next.kind==stage::Answer)
        snprintf(out,cap,"correct=%d expected=%d score=%d/%d",next.value==player.game.expected,
                 player.game.expected,player.game.points,player.game.rounds);
    else if (next.kind==stage::Try)
        snprintf(out,cap,"%s attempts=%u",player.scene.title,player.game.attempts);
    else if (next.kind==stage::Story)
        snprintf(out,cap,"Queued for speech. Gesture %s. Not performed yet.",
                 player.scene.slot<stackchan::behavior::slots?"scheduled":"off");
    else snprintf(out,cap,"Screen accepted: %s",stage::ops[next.kind]);
    ESP_LOGI(tag,"Stage accepted kind=%s",stage::ops[next.kind]);
    return ESP_OK;
}

void dismiss_card(lv_event_t *) {
    lv_point_t pos;
    lv_indev_get_point(lv_indev_active(),&pos);
    if (std::abs(pos.x-pressed.x)>=12 || std::abs(pos.y-pressed.y)>=12 ||
        lv_obj_has_flag(sheet,LV_OBJ_FLAG_HIDDEN)) return;
    lv_area_t area;
    lv_obj_get_coords(sheet,&area);
    if (pos.x<area.x1 || pos.x>area.x2 || pos.y<area.y1 || pos.y>area.y2) return;
    std::lock_guard<std::mutex> lock(stage_lock);
    player.dismiss_panel("tap");
}

int render_stage(uint32_t now,bool live,bool standby,bool interrupt,bool speaking,bool &panel) {
    std::lock_guard<std::mutex> lock(stage_lock);
    static unsigned revision;

    if (standby) player.dismiss_panel("standby");
    const bool story=player.scene.kind==stage::Story;
    const bool started=player.started,paused=player.paused;
    const unsigned phase=player.phase;
    const int beat=player.tick(now,live,face::chat_active,interrupt,speaking,
        timer_state.total || preview,face::gestures_enabled.load());
    if (story && player.ended)
        ESP_LOGI(tag,"Stage end reason=%s voice_ms=%u",player.ended,unsigned(player.elapsed));
    else if (story && !paused && player.paused)
        ESP_LOGI(tag,"Stage paused voice_ms=%u",unsigned(player.elapsed));
    else if (beat>=0 && (!started || paused || phase!=player.phase))
        ESP_LOGI(tag,"Stage beat=%u/%u mood=%s voice_ms=%u",player.phase+1,player.scene.count,
                 face::palette[beat].name,unsigned(player.elapsed));
    if (stage::ticket.load()) alpha_vision::notify_nod();
    const auto &s=player.scene;
    panel=s.panel();
    if (revision!=player.revision) {
        revision=player.revision;
        lv_obj_set_flag(sheet,LV_OBJ_FLAG_HIDDEN,!panel);
        if (panel) {
            lv_label_set_text(heading,*s.title?s.title: s.kind==stage::Score?"得分":
                              s.kind==stage::Progress?"进度":s.kind==stage::Quiz?"问题":"小苹果");
            const bool bar=s.kind==stage::Progress;
            lv_obj_set_flag(meter,LV_OBJ_FLAG_HIDDEN,!bar);
            if (bar) lv_obj_set_width(fill,252*s.value/100);
            digits[0]=0;
            if (s.kind==stage::Score || s.kind==stage::Number) {
                snprintf(digits,sizeof digits,"%d",s.value);
                lv_label_set_text(body,"");
            } else if (bar) lv_label_set_text_fmt(body,"%d%%",s.value);
            else lv_label_set_text(body,s.text);
            lv_obj_invalidate(sheet);
        }
    }
    if (panel) lv_obj_set_y(sheet,42+drawer.offset/2);
    if (render_apps(live)) {
        if (panel) {
            player.dismiss_panel("app");
            lv_obj_add_flag(sheet,LV_OBJ_FLAG_HIDDEN);
        }
        panel=true;
    }
    return beat;
}
