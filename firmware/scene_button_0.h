// Dedicated battery remote. Included once by switch_cluster.c.
// One front key, one endpoint. All destinations live in Zigbee bindings.
#ifndef SCENE_BUTTON_0_H
#define SCENE_BUTTON_0_H
#if !defined(END_DEVICE)
#error "The scene button must be built as a sleepy end device"
#endif

enum { HOLD_OFF_MS = 1000 };
static bool front_armed;

void scene_button_cancel(void) {
    front_armed = false;
}

static void front_state(zigbee_switch_cluster *cluster, uint16_t state) {
    cluster->multistate_state = state;
    // Gesture reports are sent explicitly only when classified.
}

static void front_send_once(zigbee_switch_cluster *cluster, uint8_t command) {
    // Consume the gesture even if the link dropped. Never replay a stale action.
    if (!front_armed)
        return;
    front_armed = false;
    if (hal_zigbee_get_network_status() != HAL_ZIGBEE_NETWORK_JOINED)
        return;
    hal_zigbee_cmd tx = build_onoff_cmd(cluster->endpoint, command);
    hal_zigbee_send_cmd_to_bindings(&tx);
    // One finalized gesture report. Never emit a tap at the start of a hold.
    uint16_t action = command == ZCL_CMD_ONOFF_OFF ? 2 : 1;
    hal_zigbee_send_report_attr(cluster->endpoint, ZCL_CLUSTER_MULTISTATE_INPUT_BASIC,
        ZCL_ATTR_MULTISTATE_INPUT_PRESENT_VALUE, ZCL_DATA_TYPE_UINT16, &action, sizeof(action));
}

static void front_down(void *arg) {
    zigbee_switch_cluster *cluster = arg;
    front_armed = hal_zigbee_get_network_status() == HAL_ZIGBEE_NETWORK_JOINED;
    switch_cluster_flash_indicator(cluster);
    front_state(cluster, MULTISTATE_PRESS);
}

static void front_hold(void *arg) {
    zigbee_switch_cluster *cluster = arg;
    front_send_once(cluster, ZCL_CMD_ONOFF_OFF);
    front_state(cluster, MULTISTATE_LONG_PRESS);
}

static void front_up(void *arg) {
    zigbee_switch_cluster *cluster = arg;
    const button_t *b = cluster->button;
    // The release edge can cancel a due timer before its callback runs.
    // Classify by the physical edges (excluding release debounce) in that case.
    if (front_armed) {
        uint32_t duration = b->released_at_ms - b->pressed_at_ms;
        front_send_once(cluster, duration >= HOLD_OFF_MS
                                 ? ZCL_CMD_ONOFF_OFF : ZCL_CMD_ONOFF_TOGGLE);
    }
    front_state(cluster, MULTISTATE_NOT_PRESSED);
}

static void front_init(zigbee_switch_cluster *cluster) {
    front_armed = false;
    cluster->button->long_press_duration_ms = HOLD_OFF_MS;
    cluster->button->on_press = front_down;
    cluster->button->on_release = front_up;
    cluster->button->on_long_press = front_hold;
    cluster->button->on_multi_press = NULL; // No key sequence resets this board.
}
#endif
