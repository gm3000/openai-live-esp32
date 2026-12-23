// Bounded native widgets only. No script execution, URLs, raw coordinates or actuator access.
namespace ui = dynamic_ui;
lv_obj_t *app_key,*app_panel,*app_title,*app_body,*app_bar,*app_buttons[3];
uint32_t displayed_rev;
ui::Graphic graphic;

void draw_graphic(lv_event_t *e) {
    lv_area_t a;
    lv_obj_get_coords(static_cast<lv_obj_t *>(lv_event_get_target(e)),&a);
    lv_draw_rect_dsc_t d;
    lv_draw_rect_dsc_init(&d);
    auto rect=[&](int x,int y,int w,int h,uint32_t color) {
        lv_area_t box{a.x1+x,a.y1+y,a.x1+x+w-1,a.y1+y+h-1};
        d.bg_color=lv_color_hex(color);
        lv_draw_rect(lv_event_get_layer(e),&d,&box);
    };
    for (int y=0;y<16;y++) {
        auto row=graphic.rows[y];
        for (int x=0;x<16;) {
            if (!(row & (0x8000>>x))) { ++x;continue; }
            int first=x;
            while (x<16 && (row & (0x8000>>x))) ++x;
            rect(10+2*first,16+2*y,2*(x-first),2,0xffcb66);
        }
    }
    unsigned peak=0;
    for (auto n:graphic.bars) if (n>peak) peak=n;
    if (peak) for (int i=0;i<7;i++) {
        int h=2+30*graphic.bars[i]/peak;
        rect(252+7*i,51-h,5,h,i==6?0xffcb66:0x63edc6);
    }
}

void init_apps(lv_obj_t *screen,lv_obj_t *controls) {
    ui::bus.boot=esp_random();
    app_key=lv_button_create(controls);
    lv_obj_set_size(app_key,74,46);
    lv_obj_set_style_radius(app_key,17,0);
    lv_obj_align(app_key,LV_ALIGN_CENTER,120,0);
    lv_obj_set_style_bg_color(app_key,lv_color_hex(0x254967),0);
    lv_obj_center(label(app_key,&sc_label,"应用",0xffffff));
    lv_obj_add_event_cb(app_key,[](lv_event_t *){
        auto &b=ui::bus;
        std::lock_guard<std::mutex> lock(b.lock);
        const auto now=esp_timer_get_time()/1000;
        b.enqueue(b.error || b.view.mode ? R"({"op":"sync"})" :
                  b.view.visible(now) ? R"({"op":"face"})" : R"({"op":"menu"})",now);
    },LV_EVENT_SHORT_CLICKED,nullptr);

    app_panel=face::FaceDrawing::box(screen,310,111,0x101e30);
    lv_obj_add_flag(app_panel,LV_OBJ_FLAG_HIDDEN);
    lv_obj_set_style_radius(app_panel,20,0);
    lv_obj_add_event_cb(app_panel,draw_graphic,LV_EVENT_DRAW_MAIN,nullptr);
    app_title=label(app_panel,&sc_label,"",0x63edc6);
    app_body=label(app_panel,&sc_happy,"",0xfff4e7);
    for (auto *item:{app_title,app_body}) {
        lv_obj_set_style_text_align(item,LV_TEXT_ALIGN_CENTER,0);
        lv_obj_set_width(item,304);
        lv_label_set_long_mode(item,LV_LABEL_LONG_CLIP);
    }
    lv_obj_set_pos(app_title,3,1);
    lv_obj_set_pos(app_body,3,28);
    app_bar=face::FaceDrawing::box(app_panel,296,4,0x65ebc0);
    lv_obj_set_pos(app_bar,7,62);
    for (unsigned i=0;i<3;i++) {
        auto *btn=app_buttons[i]=lv_button_create(app_panel);
        lv_obj_set_size(btn,96,39);
        lv_obj_set_style_radius(btn,17,0);
        lv_obj_set_style_bg_color(btn,lv_color_hex(i==0?0x00745d:0x30435e),0);
        lv_obj_center(label(btn,&sc_label,"",0xffffff));
        lv_obj_add_event_cb(btn,[](lv_event_t *e){
            auto &b=ui::bus;
            std::lock_guard<std::mutex> guard(b.lock);
            if (b.view.rev!=displayed_rev) return;
            for (unsigned n=0;n<3;n++) if (app_buttons[n]==lv_event_get_target(e)) {
                char json[96];
                snprintf(json,sizeof json,"{\"op\":\"tap\",\"rev\":%u,\"value\":%u}",unsigned(displayed_rev),n);
                b.enqueue(json,esp_timer_get_time()/1000);
            }
        },LV_EVENT_SHORT_CLICKED,nullptr);
    }
}

bool render_apps(bool live) {
    auto &b=ui::bus;
    static bool was_live,failed;
    const auto now=esp_timer_get_time()/1000;
    std::lock_guard<std::mutex> guard(b.lock);
    if (was_live && !live) b.end_call=true;
    was_live=live;
    b.poll(now);
    auto &v=b.view;
    if (failed!=b.error) {
        failed=b.error;
        lv_label_set_text(lv_obj_get_child(app_key,0),failed?"重试":"应用");
    }
    bool visible=v.visible(now) && !preview;
    lv_obj_set_flag(app_panel,LV_OBJ_FLAG_HIDDEN,!visible);
    if (!visible) return false;
    lv_obj_set_pos(app_panel,5,39+drawer.offset/2);
    const bool changed=displayed_rev!=v.rev;
    if (v.mode==2 && v.ms>0) {
        int pct=int(std::max<int64_t>(0,v.left(now))*v.progress/v.ms);
        lv_obj_set_width(app_bar,std::max(1,pct*296/100));
    }
    if (changed) {
        displayed_rev=v.rev;
        graphic=v.graphic;
        bool artwork=false;
        for (auto row:graphic.rows) artwork|=row!=0;
        for (auto n:graphic.bars) artwork|=n!=0;
        for (auto *item:{app_title,app_body}) {
            lv_obj_set_width(item,artwork?190:304);
            lv_obj_set_x(item,artwork?60:3);
        }
        lv_obj_invalidate(app_panel);
        lv_label_set_text(app_title,v.title);
        lv_obj_set_style_text_font(app_body,v.mode?&sc_digits:&sc_happy,0);
        lv_label_set_long_mode(app_body,LV_LABEL_LONG_SCROLL);
        lv_label_set_text(app_body,v.body);
        lv_obj_set_flag(app_bar,LV_OBJ_FLAG_HIDDEN,v.progress<0);
        if (v.progress>=0 && v.mode!=2) lv_obj_set_width(app_bar,std::max(1,std::min(100,v.progress)*296/100));
        int count=0;
        for (auto &item:v.buttons) if (*item) count++;
        for (int i=0;i<3;i++) {
            auto *btn=app_buttons[i];
            lv_obj_set_flag(btn,LV_OBJ_FLAG_HIDDEN,!*v.buttons[i]);
            if (*v.buttons[i]) {
                lv_obj_set_pos(btn,(310-count*102)/2+3+i*102,69);
                lv_label_set_text(lv_obj_get_child(btn,0),v.buttons[i]);
            }
        }
    }
    if (v.mode) {
        const auto left=v.left(now);
        int64_t ds=v.mode==1 ? left/100 : std::max<int64_t>(0,(left+999)/1000)*10;
        static int64_t previous=-1;
        if (changed || previous!=ds) {
            previous=ds;
            char text[40];
            snprintf(text,sizeof text,"%02lld:%02d:%02d.%d",(long long)(ds/36000),
                     int(ds/600%60),int(ds/10%60),int(ds%10));
            if (!ds && v.mode==2) {
                lv_obj_set_style_text_font(app_body,&sc_happy,0);
                lv_label_set_text(app_body,"时间到");
                for (auto *btn:app_buttons) lv_obj_add_flag(btn,LV_OBJ_FLAG_HIDDEN);
            } else lv_label_set_text(app_body,text);
        }
    }
    return true;
}

esp_err_t app_request(const char *args,char *out,size_t cap,bool (*cancel)(void *),void *token) {
    auto &b=ui::bus;
    snprintf(out,cap,"UI unconfirmed. Do not retry.");
    if (!cancel || cancel(token) || !face::chat_active || !args) return ESP_ERR_INVALID_STATE;
    uint32_t id;
    const auto now=esp_timer_get_time()/1000;
    {
        std::lock_guard<std::mutex> guard(b.lock);
        id=b.enqueue(args,now);
        if (!id) return ESP_ERR_INVALID_STATE;
    }
    while (esp_timer_get_time()/1000-now<2300 && !cancel(token) && face::chat_active) {
        {
            std::lock_guard<std::mutex> guard(b.lock);
            if (b.completed==id) {
                snprintf(out,cap,"%s",b.result);
                ESP_LOGI(tag,"UI ack seq=%u ms=%lld",unsigned(id),(long long)(esp_timer_get_time()/1000-now));
                return strncmp(b.result,"error:",6)?ESP_OK:ESP_ERR_INVALID_STATE;
            }
        }
        vTaskDelay(pdMS_TO_TICKS(20));
    }
    std::lock_guard<std::mutex> guard(b.lock);
    if (b.pending==id) b.pending=0;
    return ESP_ERR_TIMEOUT;
}
