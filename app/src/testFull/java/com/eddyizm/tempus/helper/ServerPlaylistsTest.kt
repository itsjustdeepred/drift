package com.eddyizm.tempus.helper

import com.eddyizm.tempus.subsonic.base.ApiResponse
import com.google.gson.Gson
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Test
import retrofit2.Response
import java.io.IOException

class ServerPlaylistsTest {
    private fun answer(json: String): Response<ApiResponse> = Response.success(Gson().fromJson(json, ApiResponse::class.java))

    @Test
    fun anErrorIsNotAnEmptyList() {
        val wrongPassword = answer("""{"subsonic-response":{"status":"failed","error":{"code":40,"message":"Wrong"}}}""")
        assertFalse(ServerPlaylists.ok(wrongPassword))
        assertThrows(IOException::class.java) { ServerPlaylists.of(wrongPassword) }
        assertThrows(IOException::class.java) { ServerPlaylists.of(Response.error(500, "".toResponseBody(null))) }
    }

    @Test
    fun noPlaylistsYet() = assertEquals(0, ServerPlaylists.of(answer("""{"subsonic-response":{"status":"ok","playlists":{}}}""")).size)
}
