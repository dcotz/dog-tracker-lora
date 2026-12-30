package com.dcotz.dogtracking

/** One interrupted hike. Tracker owns the retry counter, scheduling and consent lookup. */
data class Recovery(
    val address: String,
    val node: Long,
    val firmware: String,
    val mode: Long?,
    val phone: Boolean,
    val since: Long = now(),
    var attempts: Int = 0,
) {
    /** Equal snapshots can belong to different hikes. Only the original instance may retry. */
    internal fun ownsRetry(token: Int, session: Int, pending: Recovery?, hiking: Boolean): Boolean =
        session == token && pending === this && hiking

    /** Only resume after a complete handshake. Missing firmware or mode cannot verify a match. */
    internal fun accepts(
        currentAddress: String,
        local: Long,
        currentFirmware: String,
        currentMode: Long?,
        approved: Boolean,
    ): Boolean =
        address == currentAddress &&
            node == local &&
            firmware == currentFirmware &&
            currentFirmware.isNotBlank() &&
            currentMode != null &&
            mode == currentMode &&
            phone == approved
}
