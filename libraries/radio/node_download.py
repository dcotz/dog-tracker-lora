"""Nodes-only Meshtastic requests shared by USB, Bluetooth LE and TCP adapters."""

# Firmware PhoneAPI.h SPECIAL_NONCE_ONLY_NODES. Unlike a full config request,
# this keeps the SDK's current channel list and connection identity intact.
NODES_ONLY_ID = 69421


class NodeDownloadMixin:
    """Place before the SDK interface in the MRO to observe directory replies.

    The session serialises requests. Only the matching completion is consumed
    here. Let the original SDK maintain its node cache and handle other frames.
    """

    node_events = None

    def request_nodes(self, events):
        """Request a directory refresh without resetting the SDK connection."""
        from meshtastic.protobuf import mesh_pb2

        self.node_events = events
        self._sendToRadio(mesh_pb2.ToRadio(want_config_id=NODES_ONLY_ID))

    def _handleFromRadio(self, fromRadioBytes):
        if self.node_events is not None:
            from meshtastic.protobuf import mesh_pb2

            frame = mesh_pb2.FromRadio.FromString(bytes(fromRadioBytes))
            if frame.config_complete_id == NODES_ONLY_ID:
                # This completion belongs to our request, not the SDK handshake.
                events, self.node_events = self.node_events, None
                events.put(("nodes_complete", None))
                return
            if frame.HasField("my_info") or frame.HasField("rebooted"):
                # Older firmware can treat the nonce as a full reconfiguration.
                self.node_events.put(("error", "Unexpected full setup during node download"))
                self.node_events = None
            elif frame.HasField("node_info"):
                # Retain only directory metadata. Cached fixes are not live traffic.
                node = frame.node_info
                self.node_events.put(("directory_node", (node.num, node.user.short_name)))
        return super()._handleFromRadio(fromRadioBytes)
