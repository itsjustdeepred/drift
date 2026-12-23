package com.eddyizm.tempus.helper

import com.eddyizm.tempus.subsonic.base.ApiResponse
import com.eddyizm.tempus.subsonic.models.Playlist
import java.io.IOException

/** Server answers: servers report most errors with HTTP 200 and an "error" inside, which must not pass for an empty list. */
internal object ServerPlaylists {
    fun ok(r: retrofit2.Response<ApiResponse>): Boolean = r.isSuccessful && r.body()?.subsonicResponse?.let { it.error == null } == true

    /** The answer itself; throws if it is an error, with the server's message when there is one. */
    fun checked(r: retrofit2.Response<ApiResponse>): retrofit2.Response<ApiResponse> {
        if (!ok(r)) throw IOException(r.body()?.subsonicResponse?.error?.message ?: "HTTP ${r.code()}")
        return r
    }

    /** The playlists in the answer; throws if it is an error, so nobody creates again the ones already there. */
    fun of(r: retrofit2.Response<ApiResponse>): List<Playlist> {
        if (!ok(r)) throw IOException("playlists: HTTP ${r.code()} ${r.body()?.subsonicResponse?.error?.message.orEmpty()}")
        return r.body()?.subsonicResponse?.playlists?.playlists.orEmpty()
    }
}
