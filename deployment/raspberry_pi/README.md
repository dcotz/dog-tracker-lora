# Raspberry Pi deployment · future scope

The merged [web dashboard](../../apps/web/README.md) runs from the [Python service launcher](../../backend/tracking_service/README.md#first-launch) on a PC or Mac. A Pi is optional. This directory contains no installer, service unit, boot configuration or VPN setup.

Before adopting an unattended host, verify the OS and Python dependencies, USB or Bluetooth permissions or Wi-Fi reachability, storage durability, clock synchronisation, restart behaviour and the [manual dashboard checks](../../apps/web/README.md#field-check). The current launcher is a foreground process. A saved tracking flag cannot collect positions during an outage.

Remote access via a private VPN is a separate future deployment decision. Keep the current HTTP service on loopback or a trusted private LAN. Do not publish the dashboard or the receiver TCP port to the internet.
