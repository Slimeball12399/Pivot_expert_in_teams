// BLE provisioning (network_prov_mgr, the IDF 5.5 successor of wifi_prov_mgr), security 1.
// Endpoint "pivot-config" takes {"device_id","device_token","server_host","udp_port","tcp_port"};
// the app must send it BEFORE the Wi-Fi credentials. Stopping frees all BT memory (FREE_BTDM),
// so BLE cannot reopen in the same boot: net_task reboots into provisioning instead.
#pragma once

namespace ble_prov {
bool start();
void stop();
bool active();
bool canStart();
bool lingering();
void releaseMemory();
bool provisioned();
void tick();
}
