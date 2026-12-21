package com.eddyizm.tempus.helper

import com.eddyizm.tempus.subsonic.base.ApiResponse
import com.eddyizm.tempus.subsonic.models.Playlist
import java.io.IOException

/** Answers about playlists: servers report most errors with HTTP 200 and an "error" inside, which must not pass for "no playlists". */
internal object ServerPlaylists {
    fun ok(r: retrofit2.Response<ApiResponse>): Boolean = r.isSuccessful && r.body()?.subsonicResponse?.let { it.error == null } == true

    /** The playlists in the answer; throws if it is an error, so nobody creates again the ones already there. */
    fun of(r: retrofit2.Response<ApiResponse>): List<Playlist> {
        if (!ok(r)) throw IOException("playlists: HTTP ${r.code()} ${r.body()?.subsonicResponse?.error?.message.orEmpty()}")
        return r.body()?.subsonicResponse?.playlists?.playlists.orEmpty()
    }
}
