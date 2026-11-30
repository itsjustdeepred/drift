package com.eddyizm.tempus.flavor

import android.app.Activity
import android.net.Uri
import android.os.Bundle
import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import androidx.media3.exoplayer.source.MediaSource
import com.eddyizm.tempus.helper.UndertowCatalog
import com.eddyizm.tempus.subsonic.models.Child
import com.google.gson.JsonElement
import com.google.gson.JsonObject

/**
 * What the shared code asks of the build it runs in. Drift: every song comes from the music server,
 * so most answers are "nothing special". Drift Lite has a class with the same name and functions.
 */
object FlavorHooks {
    @JvmStatic fun isPhoneTrack(id: String?): Boolean = false
    @JvmStatic fun phoneTrackUri(id: String): Uri? = null
    @JvmStatic fun phoneTrack(id: String): Child? = null
    @JvmStatic fun isPhoneTrackLiked(id: String): Boolean = false
    @JvmStatic fun setPhoneTrackLiked(id: String, liked: Boolean) = Unit
    @JvmStatic fun speakerUrl(id: String): String? = null
    /** Drift streams from the server: nothing to stop. */
    @JvmStatic fun stopSpeakerServer() {}
    @JvmStatic fun mediaSource(item: MediaItem): MediaSource? = null
    @JvmStatic fun fetchLyrics(id: String, title: String?, artist: String?, duration: Int): String? = null
    @JvmStatic fun prefetchNext(player: Player) = Unit
    @JvmStatic fun onPlayed(item: MediaItem?, submission: Boolean) = Unit
    /** "Add to playlist": the playlists on the server. */
    @JvmStatic fun showPlaylistPicker(activity: androidx.fragment.app.FragmentActivity, songs: List<Child>) {
        com.eddyizm.tempus.ui.dialog.PlaylistChooserDialog().apply {
            arguments = Bundle().apply { putParcelableArrayList(com.eddyizm.tempus.util.Constants.TRACKS_OBJECT, ArrayList(songs)) }
        }.show(activity.supportFragmentManager, null)
    }
    @JvmStatic fun artistPageByName(name: String): Pair<Int, Bundle>? = null
    @JvmStatic fun backupExtra(): Pair<String, JsonElement>? = null
    @JvmStatic fun restoreExtra(root: JsonObject) = Unit
    /** First run done = signed in to a server (the battery prompt waits until then). */
    @JvmStatic val onboarded: Boolean
        get() = com.eddyizm.tempus.util.Preferences.getPassword() != null || com.eddyizm.tempus.util.Preferences.getToken() != null

    /** Charts and editorial playlists. */
    @JvmStatic val catalog: com.eddyizm.tempus.helper.DriftSpotify.Source get() = UndertowCatalog
    /** App start: checks for a new version; the login screen decides the rest. */
    @JvmStatic fun startWithoutLogin(activity: Activity): Boolean {
        com.eddyizm.tempus.helper.AppUpdater.check(activity)
        return false
    }
    /** Back in the app: an update waiting for the "install unknown apps" permission continues. */
    @JvmStatic fun onResume(activity: Activity) = com.eddyizm.tempus.helper.AppUpdater.resumePending(activity)
    /** After the daily refresh of followed playlists: new releases from the artists you follow. */
    @JvmStatic fun afterDailySync(context: android.content.Context) {
        if (com.eddyizm.tempus.helper.Undertow.enabled) com.eddyizm.tempus.helper.DriftReleases.check(context)
    }
    /** Android Auto: Undertow's "Made for you" mixes. */
    @JvmStatic fun autoMixesAvailable(): Boolean = com.eddyizm.tempus.helper.DriftMixes.enabled
    @JvmStatic fun autoMixes(): List<com.eddyizm.tempus.service.DriftAuto.Mix>? =
        com.eddyizm.tempus.helper.DriftMixes.fetch()?.mixes?.map { com.eddyizm.tempus.service.DriftAuto.Mix(it.key, it.title, it.subtitle, it.trackIds) }
    @JvmStatic fun autoPhoneLists(): List<com.eddyizm.tempus.service.DriftAuto.PhoneList> = emptyList()
    @JvmStatic fun autoPhoneListTracks(ref: String): List<Child>? = null
    /** Songs with Undertow's content exclusions applied (off unless set up). */
    @JvmStatic fun filterSongs(songs: List<Child>?): List<Child>? = com.eddyizm.tempus.helper.DriftKids.filter(songs)
    /** Waveform bars for the seek bar, from Undertow (blocking). */
    @JvmStatic fun waveform(songId: String): IntArray? = com.eddyizm.tempus.helper.DriftMixes.wave(songId)
    @JvmStatic val albumPageId: Int get() = com.eddyizm.tempus.R.id.albumPageFragment
    @JvmStatic val artistPageId: Int get() = com.eddyizm.tempus.R.id.artistPageFragment
    /** Navigation action to the login screen from the current destination (0 = none). */
    @JvmStatic fun loginActionFrom(destinationId: Int): Int = when (destinationId) {
        com.eddyizm.tempus.R.id.landingFragment -> com.eddyizm.tempus.R.id.action_landingFragment_to_loginFragment
        com.eddyizm.tempus.R.id.settingsFragment -> com.eddyizm.tempus.R.id.action_settingsFragment_to_loginFragment
        com.eddyizm.tempus.R.id.homeFragment -> com.eddyizm.tempus.R.id.action_homeFragment_to_loginFragment
        else -> 0
    }
    @JvmStatic fun homeActionFrom(destinationId: Int): Int = when (destinationId) {
        com.eddyizm.tempus.R.id.landingFragment -> com.eddyizm.tempus.R.id.action_landingFragment_to_homeFragment
        com.eddyizm.tempus.R.id.loginFragment -> com.eddyizm.tempus.R.id.action_loginFragment_to_homeFragment
        else -> 0
    }
    /** Albums and artists kept out of mixes by Undertow's content exclusions. */
    @JvmStatic fun excludedAlbums(): Set<String> = com.eddyizm.tempus.helper.DriftMixes.kidsAlbums()
    @JvmStatic fun excludedArtists(): Set<String> = com.eddyizm.tempus.helper.DriftMixes.kidsArtists()
    /** Undertow address, token, test and web panel. */
    @JvmStatic fun setupServerSettings(fragment: androidx.preference.PreferenceFragmentCompat) {
        // Drift Lite's own items (profile, "Save to Google Drive") have no place here
        for (key in listOf("lite_profile", "settings_drive_backup")) {
            fragment.findPreference<androidx.preference.Preference>(key)?.let { it.parent?.removePreference(it) }
        }
        com.eddyizm.tempus.helper.UndertowSettings.setup(fragment)
    }
    @JvmStatic fun restartOnboarding() = Unit
    /** Opens a link to a server item (album, artist, playlist, song). */
    @JvmStatic fun openAssetLink(activity: com.eddyizm.tempus.ui.activity.MainActivity, link: com.eddyizm.tempus.util.AssetLinkUtil.AssetLink) =
        com.eddyizm.tempus.util.AssetLinkNavigator(activity).open(link)
    /** Asks the companion server to find synced lyrics the music server lacks; true if there are some now (blocking). */
    @JvmStatic fun fetchServerLyrics(songId: String): Boolean = com.eddyizm.tempus.helper.Undertow.fetchLyrics(songId)
    /** The name shown on top of Settings: the server user. */
    @JvmStatic var profileName: String?
        get() = null
        set(v) = Unit
    @androidx.compose.runtime.Composable fun SettingsMusicCard() = Unit
}
