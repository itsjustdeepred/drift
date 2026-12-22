package com.eddyizm.tempus.ui.fragment

import com.eddyizm.tempus.ui.components.SpotifyCard

import com.eddyizm.tempus.ui.components.DriftPalette
import android.content.ComponentName
import android.os.Build
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import androidx.annotation.OptIn
import androidx.annotation.StringRes

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.sizeIn
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyHorizontalGrid
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.material3.minimumInteractiveComponentSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.livedata.observeAsState
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.blur
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.ComposeView
import androidx.compose.ui.platform.ViewCompositionStrategy
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.fragment.app.Fragment
import androidx.lifecycle.LiveData
import androidx.lifecycle.ViewModelProvider
import androidx.media3.common.util.UnstableApi
import androidx.media3.session.MediaBrowser
import androidx.media3.session.SessionToken
import androidx.navigation.fragment.NavHostFragment
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.launch
import com.bumptech.glide.integration.compose.ExperimentalGlideComposeApi
import com.bumptech.glide.integration.compose.GlideImage
import com.eddyizm.tempus.R
import com.eddyizm.tempus.glide.CustomGlideRequest
import com.eddyizm.tempus.helper.HomeFavorites
import com.eddyizm.tempus.helper.HomeTile
import com.eddyizm.tempus.service.MediaManager
import com.eddyizm.tempus.service.MediaService
import com.eddyizm.tempus.subsonic.models.AlbumID3
import com.eddyizm.tempus.subsonic.models.ArtistID3
import com.eddyizm.tempus.subsonic.models.Child
import com.eddyizm.tempus.subsonic.models.Playlist
import com.eddyizm.tempus.ui.activity.MainActivity
import com.eddyizm.tempus.util.Constants
import com.eddyizm.tempus.util.Preferences
import com.eddyizm.tempus.viewmodel.HomeViewModel
import com.google.common.util.concurrent.ListenableFuture

/**
 * Drift: Compose home. Spotify layout (filters, shortcuts, horizontal rows),
 * with a "futuristic" look: animated aurora background, glass and glows.
 */
@OptIn(UnstableApi::class)
class DriftHomeFragment : Fragment() {

    private lateinit var homeViewModel: HomeViewModel
    private val playlistRepository by lazy { com.eddyizm.tempus.repository.PlaylistRepository() }
    private var browser: ListenableFuture<MediaBrowser>? = null
    private val madeForYou = androidx.compose.runtime.mutableStateOf<List<Playlist>>(emptyList())
    private val missing = androidx.compose.runtime.mutableStateOf<List<com.eddyizm.tempus.helper.DriftMixes.MissingRelease>>(emptyList())
    private val spotify = androidx.compose.runtime.mutableStateOf<List<com.eddyizm.tempus.helper.DriftSpotify.Entry>>(emptyList())
    private val followed = androidx.compose.runtime.mutableStateOf<List<com.eddyizm.tempus.helper.DriftSpotify.Followed>>(emptyList())
    private val kidsAlbums = androidx.compose.runtime.mutableStateOf(com.eddyizm.tempus.helper.DriftMixes.kidsAlbums())
    private val kidsArtists = androidx.compose.runtime.mutableStateOf(com.eddyizm.tempus.helper.DriftMixes.kidsArtists())


    override fun onCreateView(inflater: LayoutInflater, container: ViewGroup?, savedInstanceState: Bundle?): View {
        homeViewModel = ViewModelProvider(requireActivity())[HomeViewModel::class.java]
        val owner = this
        return ComposeView(requireContext()).apply {
            setViewCompositionStrategy(ViewCompositionStrategy.DisposeOnViewTreeLifecycleDestroyed)
            setContent {
                // each getter starts a request while its LiveData is still empty: ask once, not on every recomposition
                val vo = viewLifecycleOwner
                DriftHome(
                    recent = remember { homeViewModel.getRecentlyPlayedAlbumList(vo) },
                    newReleases = remember { homeViewModel.getRecentlyReleasedAlbums(vo) },
                    added = remember { homeViewModel.getMostRecentlyAddedAlbums(vo) },
                    mostPlayed = remember { homeViewModel.getMostPlayedAlbums(vo) },
                    artists = remember { homeViewModel.getStarredArtistsSample(vo) },
                    discover = remember { homeViewModel.getDiscoverSongSample(vo) },
                    // every playlist, not a preview: a favorite must never be missing
                    playlists = remember { playlistRepository.getSortedPlaylists(Preferences.getHomeSortPlaylists()) },
                    pinned = remember { playlistRepository.pinnedPlaylists },
                    madeForYou = madeForYou.value,
                    missing = missing.value,
                    spotify = spotify.value,
                    followed = followed.value,
                    kidsAlbums = kidsAlbums.value,
                    kidsArtists = kidsArtists.value,
                    actions = owner.actions,
                )
            }
        }
    }

    override fun onStart() {
        super.onStart()
        HomeFavorites.refresh()  // the server may have changed
        playlistRepository.refreshAllPlaylists()  // playlists made or deleted elsewhere
        viewLifecycleOwner.lifecycleScope.launch {
            kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { com.eddyizm.tempus.helper.DriftSpotify.catalog() }
                ?.let { spotify.value = it }
        }
        viewLifecycleOwner.lifecycleScope.launch {
            kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { com.eddyizm.tempus.helper.DriftSpotify.followed() }
                ?.let { followed.value = it }
        }
        viewLifecycleOwner.lifecycleScope.launch {
            val r = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
                val res = com.eddyizm.tempus.helper.DriftMixes.fetch()
                if (res != null) runCatching { com.eddyizm.tempus.helper.DriftMixes.sync(res) }
                val pls = runCatching {
                    com.eddyizm.tempus.App.getSubsonicClientInstance(false).playlistClient.playlists.execute()
                        .body()?.subsonicResponse?.playlists?.playlists.orEmpty()
                }.getOrDefault(emptyList())
                res to pls
            }
            val order = r.first?.mixes?.map { com.eddyizm.tempus.helper.DriftMixes.PREFIX + it.title }.orEmpty()
            madeForYou.value = r.second.filter { it.name?.startsWith(com.eddyizm.tempus.helper.DriftMixes.PREFIX) == true }
                .sortedBy { order.indexOf(it.name).let { i -> if (i < 0) 99 else i } }
            missing.value = r.first?.mixes?.flatMap { it.missing }.orEmpty()
            r.first?.let { if (it.kidsAlbums.isNotEmpty()) { kidsAlbums.value = it.kidsAlbums; kidsArtists.value = it.kidsArtists } }
        }
        browser = MediaBrowser.Builder(
            requireContext(),
            SessionToken(requireContext(), ComponentName(requireContext(), MediaService::class.java))
        ).buildAsync()
    }

    override fun onStop() {
        browser?.let { MediaBrowser.releaseFuture(it) }
        super.onStop()
    }

    private fun nav(dest: Int, bundle: Bundle) =
        NavHostFragment.findNavController(this).navigate(dest, bundle)

    private fun peek() = (activity as? MainActivity)?.setBottomSheetInPeek(true)

    private fun play(songs: List<Child>?, index: Int = 0) {
        val b = browser ?: return
        if (songs.isNullOrEmpty()) return
        MediaManager.startQueue(b, songs, index)
        peek()
    }

    /**
     * Observes a LiveData once: [block] gets the first non-empty list, [onEmpty] runs when the request ends
     * with nothing. These LiveData start out holding an empty list, so only the first empty value is skipped.
     */
    private fun <T> once(data: LiveData<List<T>>, onEmpty: () -> Unit, block: (List<T>) -> Unit) {
        val owner = viewLifecycleOwner
        val obs = object : androidx.lifecycle.Observer<List<T>> {
            private var initial = true
            override fun onChanged(value: List<T>) {
                val first = initial
                initial = false
                if (value.isNotEmpty()) { data.removeObserver(this); block(value) }
                else if (!first) { data.removeObserver(this); onEmpty() }
            }
        }
        data.observe(owner, obs)
    }

    /** Callbacks may fire after the fragment is detached: never requireContext() here. */
    private fun toast(@StringRes msg: Int, vararg args: Any) {
        context?.let { android.widget.Toast.makeText(it.applicationContext, it.getString(msg, *args), android.widget.Toast.LENGTH_SHORT).show() }
    }

    private fun toggleFavorite(t: HomeTile) {
        when (t) {
            is HomeTile.A -> HomeFavorites.toggle(t.album)
            is HomeTile.P -> if (t.favorite) playlistRepository.unpin(t.playlist.id) else {
                playlistRepository.pin(t.playlist.id)
                HomeFavorites.setHidden(t.key, false)
            }
        }
    }

    /** Last requested mix: if the user taps another mix before it arrives, the old one is ignored. */
    private var mixRequest = 0

    val actions = HomeActions(
        openAlbum = { a -> nav(R.id.albumPageFragment, Bundle().apply { putParcelable(Constants.ALBUM_OBJECT, a) }) },
        albumMenu = { a -> nav(R.id.albumBottomSheetDialog, Bundle().apply { putParcelable(Constants.ALBUM_OBJECT, a.strippedForNav()) }) },
        playlistMenu = { p -> nav(R.id.playlistRowBottomSheetDialog, Bundle().apply { putParcelable(Constants.PLAYLIST_OBJECT, p) }) },
        favorite = { t -> toggleFavorite(t) },
        removeFromHome = { t ->
            if (t.favorite) toggleFavorite(t)
            HomeFavorites.setHidden(t.key, true)
        },
        openArtist = { a -> nav(R.id.artistPageFragment, Bundle().apply { putParcelable(Constants.ARTIST_OBJECT, a) }) },
        openPlaylist = { p -> nav(R.id.playlistPageFragment, Bundle().apply { putParcelable(Constants.PLAYLIST_OBJECT, p) }) },
        openSettings = { nav(R.id.settingsFragment, Bundle()) },
        // Drift: "Recognize" opens Search and starts listening right away
        recognize = { nav(R.id.searchFragment, Bundle().apply { putBoolean(DriftSearchFragment.ARG_RECOGNIZE, true) }) },
        playSongs = { songs, i -> play(songs, i) },
        // New LiveData for each request (the HomeViewModel ones are shared across taps)
        artistMix = { a -> val n = ++mixRequest
            val nothing: () -> Unit = { if (n == mixRequest) toast(R.string.fixf_mix_empty) }
            once(com.eddyizm.tempus.repository.ArtistRepository().getTopSongs(a.name, 10),
                // no top songs (or the request failed): fall back to the artist's instant mix
                onEmpty = {
                    if (n == mixRequest) {
                        if (a.id.isNullOrBlank()) nothing()
                        else once(com.eddyizm.tempus.repository.ArtistRepository().getInstantMix(a, 20), nothing) { if (n == mixRequest) play(it) }
                    }
                }) { if (n == mixRequest) play(it) } },
        radioFrom = { seed -> val n = ++mixRequest
            once(com.eddyizm.tempus.repository.SongRepository().getInstantMix(seed.id, com.eddyizm.tempus.util.Constants.SeedType.TRACK, 20),
                onEmpty = { if (n == mixRequest) toast(R.string.fixf_mix_empty) }) { if (n == mixRequest) play(it) } },
        openAlbumList = { key -> nav(R.id.albumListPageFragment, Bundle().apply { putString(key, key) }) },
        openMissing = { nav(R.id.driftMissingFragment, Bundle()) },
        openPlaylists = { nav(R.id.playlistCatalogueFragment, Bundle().apply { putString(Constants.PLAYLIST_ALL, Constants.PLAYLIST_ALL) }) },
        openMixes = { nav(R.id.playlistCatalogueFragment, Bundle().apply {
            putString(Constants.PLAYLIST_ALL, Constants.PLAYLIST_ALL); putBoolean(Constants.PLAYLIST_MIXES, true)
        }) },
        openSpotify = { nav(R.id.driftSpotifyFragment, Bundle()) },
        openSpotifyPlaylist = { e -> nav(R.id.driftSpotifyPlaylistFragment, DriftSpotifyPlaylistFragment.args(e.id, e.name, e.cover)) },
        openRemoteAlbum = { rel -> nav(R.id.driftRemoteAlbumFragment, DriftRemoteAlbumFragment.args(rel.deezerId, rel.title, rel.artist, rel.cover)) },
        requestAlbum = { rel ->
            viewLifecycleOwner.lifecycleScope.launch {
                val ok = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { com.eddyizm.tempus.helper.DriftMixes.requestAlbum(rel.deezerId) }
                if (ok) toast(R.string.drift_home_asked_lidarr, rel.title) else toast(R.string.drift_home_download_failed)
            }
        },
    )
}

class HomeActions(
    val openAlbum: (AlbumID3) -> Unit,
    val albumMenu: (AlbumID3) -> Unit,
    val playlistMenu: (Playlist) -> Unit,
    val favorite: (HomeTile) -> Unit,
    val removeFromHome: (HomeTile) -> Unit,
    val openArtist: (ArtistID3) -> Unit,
    val openPlaylist: (Playlist) -> Unit,
    val openSettings: () -> Unit,
    val recognize: () -> Unit,
    val playSongs: (List<Child>, Int) -> Unit,
    val artistMix: (ArtistID3) -> Unit,
    val radioFrom: (Child) -> Unit,
    val requestAlbum: (com.eddyizm.tempus.helper.DriftMixes.MissingRelease) -> Unit,
    val openAlbumList: (String) -> Unit,
    val openMissing: () -> Unit,
    val openPlaylists: () -> Unit,
    val openMixes: () -> Unit,
    val openRemoteAlbum: (com.eddyizm.tempus.helper.DriftMixes.MissingRelease) -> Unit,
    val openSpotify: () -> Unit,
    val openSpotifyPlaylist: (com.eddyizm.tempus.helper.DriftSpotify.Entry) -> Unit,
)

// ---------------------------------------------------------------- palette

private val Bg get() = DriftPalette.bg
private val Accent get() = com.eddyizm.tempus.helper.DriftAccent.compose
private val Cyan = Color(0xFF22D3EE)
private val Violet = Color(0xFF8B5CF6)
private val TextHi get() = DriftPalette.text
private val TextLo get() = DriftPalette.textLo
private val Glass get() = DriftPalette.glass
private val GlassBorder get() = DriftPalette.divider
/** Chips over the blurred cover: a translucent grey, readable on any color behind it. */
private val ChipFill get() = if (DriftPalette.dark) Color(0x3D8E8E93) else Color(0x298E8E93)
/** Glass panel: frosted white in the light theme, frosted grey in the dark one. */
private val Panel get() = if (DriftPalette.dark) Color(0x662C2C2E) else Color(0xA6FFFFFF)

private val Display = FontFamily.Default

private enum class Filter(@StringRes val label: Int) {
    ALL(R.string.drift_home_filter_all), MUSIC(R.string.drift_home_filter_music), MIX(R.string.drift_home_filter_mix), NEW(R.string.drift_group_releases)
}

// ---------------------------------------------------------------- screen

@Composable
private fun DriftHome(
    recent: LiveData<List<AlbumID3>>,
    newReleases: LiveData<List<AlbumID3>>,
    added: LiveData<List<AlbumID3>>,
    mostPlayed: LiveData<List<AlbumID3>>,
    artists: LiveData<List<ArtistID3>>,
    discover: LiveData<List<Child>>,
    playlists: LiveData<List<Playlist>>,
    pinned: LiveData<List<com.eddyizm.tempus.model.PinnedPlaylist>>,
    madeForYou: List<Playlist>,
    missing: List<com.eddyizm.tempus.helper.DriftMixes.MissingRelease>,
    spotify: List<com.eddyizm.tempus.helper.DriftSpotify.Entry> = emptyList(),
    followed: List<com.eddyizm.tempus.helper.DriftSpotify.Followed> = emptyList(),
    kidsAlbums: Set<String>,
    kidsArtists: Set<String>,
    actions: HomeActions,
) {
    // "Exclude kids": no kids' music on the home (shortcuts, album rows, artists)
    fun List<AlbumID3>?.noKids() = orEmpty().filter { it.id !in kidsAlbums && it.artistId !in kidsArtists }
    val recentL = recent.observeAsState(emptyList()).value.noKids()
    val newL = newReleases.observeAsState(emptyList()).value.noKids()
    val addedL = added.observeAsState(emptyList()).value.noKids()
    val mostL = mostPlayed.observeAsState(emptyList()).value.noKids()
    val artistsL = artists.observeAsState(emptyList()).value.orEmpty().filter { it.id !in kidsArtists }
    val discoverL = discover.observeAsState(emptyList()).value.orEmpty().filter { it.albumId !in kidsAlbums && it.artistId !in kidsArtists }
    val playlistsL by playlists.observeAsState(emptyList())
    val pinnedL by pinned.observeAsState(emptyList())
    val favoriteAlbums by HomeFavorites.albums.observeAsState(emptyList())
    val hiddenTiles by HomeFavorites.hidden.observeAsState(emptySet())
    var filter by rememberSaveable { mutableStateOf(Filter.ALL) }
    // missing releases already requested (deezer ids): kept above the lazy rows, whose items come and go
    val askedReleases = remember { mutableStateListOf<Long>() }

    val show = { f: Filter -> filter == Filter.ALL || filter == f }
    val heroCover = recentL.orEmpty().firstOrNull()?.coverArtId ?: discoverL.orEmpty().firstOrNull()?.coverArtId

    Box(Modifier.fillMaxSize().background(Bg)) {
        CoverWash(heroCover)
        LazyColumn(
            modifier = Modifier.fillMaxSize(),
            contentPadding = PaddingValues(bottom = com.eddyizm.tempus.ui.components.DriftDimens.bottomBar),
        ) {
            item(key = "top") {
                Column(Modifier.statusBarsPadding().padding(top = 8.dp)) {
                    TopBar(filter, onFilter = { filter = it }, onAvatar = actions.openSettings,
                        onRecognize = actions.recognize)  // recognition runs on the phone, Undertow only for downloads
                    Greeting()
                }
            }

            if (filter == Filter.ALL || filter == Filter.MUSIC) {
                val tiles = HomeFavorites.panel(pinnedL.orEmpty().map { it.playlistId }.toSet(), favoriteAlbums, recentL, playlistsL.orEmpty(), hiddenTiles, HomeFavorites.suggest)
                if (tiles.isNotEmpty()) item(key = "shortcuts") { FavoritesPanel(tiles, actions) }
            }

            if (show(Filter.MIX) && madeForYou.isNotEmpty()) item(key = "made_for_you") {
                Section(stringResource(R.string.drift_home_made_for_you), null, actions.openMixes) {
                    LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                        itemsIndexed(madeForYou, key = { i, p -> "$i:${p.id}" }) { i, p -> MadeForYouCard(p, i, onLongClick = { actions.playlistMenu(p) }) { actions.openPlaylist(p) } }
                    }
                }
            }

            if (show(Filter.MIX) && followed.isNotEmpty()) item(key = "followed") {
                val newCount = followed.count { it.hasNew }
                Section(stringResource(R.string.drift_group_followed), if (newCount > 0) stringResource(R.string.drift_home_followed_new, newCount) else null, actions.openSpotify) {
                    LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                        itemsIndexed(followed.sortedByDescending { it.hasNew }, key = { i, f -> "$i:${f.entry.id}" }) { _, f -> SpotifyCard(f.entry, hasNew = f.hasNew) { actions.openSpotifyPlaylist(f.entry) } }
                    }
                }
            }

            if (show(Filter.MIX) && spotify.isNotEmpty()) item(key = "charts") {
                Section(stringResource(R.string.drift_home_charts_playlists), null, actions.openSpotify) {
                    LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                        itemsIndexed(spotify.take(12), key = { i, e -> "$i:${e.id}" }) { _, e -> SpotifyCard(e) { actions.openSpotifyPlaylist(e) } }
                    }
                }
            }

            if (show(Filter.MIX)) {
                val seed = discoverL.orEmpty().firstOrNull()
                if (seed != null) item(key = "hero_radio") {
                    HeroRadio(seed) { actions.radioFrom(seed) }
                }
                // Favorite artists; if there are none, the artists of recently/most played albums
                val mixArtists = artistsL.orEmpty().ifEmpty {
                    (recentL.orEmpty() + mostL.orEmpty())
                        .filter { !it.artistId.isNullOrBlank() && it.artist != null && !it.artist!!.contains("Various", true) }
                        .distinctBy { it.artistId }
                        .map { ArtistID3(id = it.artistId, name = it.artist, coverArtId = it.coverArtId) }
                }
                if (mixArtists.isNotEmpty()) item(key = "artist_mixes") {
                    Section(stringResource(R.string.drift_home_your_mixes), null) {
                        LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                            itemsIndexed(mixArtists.take(10), key = { i, a -> "$i:${a.id}" }) { _, a -> MixCard(a) { actions.artistMix(a) } }
                        }
                    }
                }
            }

            if (show(Filter.MUSIC)) albumRow(this, R.string.drift_home_recently_played, null, recentL.orEmpty(), actions, Constants.ALBUM_RECENTLY_PLAYED)
            if (show(Filter.NEW)) albumRow(this, R.string.drift_group_releases, null, newL.orEmpty(), actions, Constants.ALBUM_NEW_RELEASES)
            if (show(Filter.NEW)) albumRow(this, R.string.drift_home_recently_added, null, addedL.orEmpty(), actions, Constants.ALBUM_RECENTLY_ADDED)
            if (show(Filter.NEW) && missing.isNotEmpty()) item(key = "missing_releases") {
                Section(stringResource(R.string.drift_home_missing_releases), null, actions.openMissing) {
                    LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                        itemsIndexed(missing, key = { i, rel -> "$i:${rel.deezerId}" }) { _, rel ->
                            MissingCard(rel, asked = rel.deezerId in askedReleases, onOpen = { actions.openRemoteAlbum(rel) }) {
                                askedReleases.add(rel.deezerId); actions.requestAlbum(rel)
                            }
                        }
                    }
                }
            }
            if (show(Filter.MUSIC)) albumRow(this, R.string.drift_home_most_played, null, mostL.orEmpty(), actions, Constants.ALBUM_MOST_PLAYED)

            if (show(Filter.MUSIC) && artistsL.orEmpty().isNotEmpty()) item(key = "artists") {
                Section(stringResource(R.string.drift_home_artists_you_love), null) {
                    LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                        itemsIndexed(artistsL.orEmpty(), key = { i, a -> "$i:${a.id}" }) { _, a -> ArtistBubble(a) { actions.openArtist(a) } }
                    }
                }
            }

            if (show(Filter.MIX) && discoverL.orEmpty().isNotEmpty()) item(key = "rediscover") {
                Section(stringResource(R.string.drift_home_rediscover), null) {
                    Column(Modifier.padding(horizontal = 16.dp)) {
                        discoverL.orEmpty().take(6).forEachIndexed { i, s ->
                            SongRow(s) { actions.playSongs(discoverL.orEmpty(), i) }
                        }
                    }
                }
            }
        }
    }
}

private fun albumRow(scope: androidx.compose.foundation.lazy.LazyListScope, @StringRes title: Int, subtitle: String?, albums: List<AlbumID3>, actions: HomeActions, moreKey: String? = null) {
    if (albums.isEmpty()) return
    scope.item(key = "albums:$title") {
        Section(stringResource(title), subtitle, moreKey?.let { k -> { actions.openAlbumList(k) } }) {
            LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                itemsIndexed(albums, key = { i, a -> "$i:${a.id}" }) { _, a -> AlbumCard(a, onLongClick = { actions.albumMenu(a) }) { actions.openAlbum(a) } }
            }
        }
    }
}

// ---------------------------------------------------------------- pieces

/** The last cover, blurred and faint behind the top of the page: what the glass panel lets through. */
@kotlin.OptIn(ExperimentalGlideComposeApi::class)
@Composable
private fun CoverWash(coverId: String?) {
    if (coverId == null || Build.VERSION.SDK_INT < Build.VERSION_CODES.S) return
    Box(Modifier.fillMaxWidth().height(420.dp)) {
        GlideImage(
            model = CustomGlideRequest.createUrl(coverId, 200),
            contentDescription = null,
            contentScale = ContentScale.Crop,
            modifier = Modifier.fillMaxSize().blur(90.dp),
            alpha = if (DriftPalette.dark) 0.30f else 0.22f,
        )
        Box(Modifier.fillMaxSize().background(Brush.verticalGradient(0f to Bg.copy(alpha = 0.2f), 1f to Bg)))
    }
}

@Composable
private fun TopBar(filter: Filter, onFilter: (Filter) -> Unit, onAvatar: () -> Unit, onRecognize: (() -> Unit)? = null) {
    val name = Preferences.getUser() ?: "?"
    Row(
        Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        val settingsLabel = stringResource(R.string.lite_settings)
        Box(
            Modifier.minimumInteractiveComponentSize().size(36.dp).clip(CircleShape)
                .background(DriftPalette.cardHi)
                .clickable(role = Role.Button, onClick = onAvatar)
                .clearAndSetSemantics { contentDescription = settingsLabel },
            contentAlignment = Alignment.Center,
        ) { Text(name.take(1).uppercase(), color = TextHi, fontWeight = FontWeight.SemiBold, fontSize = 15.sp) }
        Spacer(Modifier.width(10.dp))
        LazyRow(Modifier.weight(1f), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            items(Filter.entries.toList()) { f ->
                val sel = f == filter
                Box(
                    Modifier.clip(RoundedCornerShape(50))
                        .background(if (sel) TextHi else ChipFill)
                        .selectable(selected = sel, role = Role.Tab) { onFilter(if (sel && f != Filter.ALL) Filter.ALL else f) }
                        .padding(horizontal = 16.dp, vertical = 8.dp),
                ) {
                    Text(stringResource(f.label), color = if (sel) Bg else TextHi, fontSize = 14.sp, fontWeight = FontWeight.Medium)
                }
            }
        }
        // Drift: shortcut to "Recognize song"
        if (onRecognize != null) {
            Spacer(Modifier.width(6.dp))
            RecognizeMicButton(TextHi, onRecognize)
        }
    }
}

@Composable
private fun Greeting() {
    // Drift: simple greeting with the user name
    val u = com.eddyizm.tempus.util.Preferences.getUser().orEmpty().substringBefore('@').trim()
    val g = if (u.isEmpty()) stringResource(R.string.drift_home_hello) else stringResource(R.string.drift_home_hello_name, u.replaceFirstChar { it.titlecase() })
    Text(
        g, color = TextHi, fontSize = 34.sp, fontWeight = FontWeight.Bold, fontFamily = Display,
        letterSpacing = (-0.5).sp, modifier = Modifier.padding(start = 16.dp, top = 14.dp, bottom = 14.dp),
    )
}

/** Glass panel under the greeting: the favorites, then a few suggestions, in two rows that scroll sideways. */
@Composable
private fun FavoritesPanel(tiles: List<HomeTile>, actions: HomeActions) {
    val shape = RoundedCornerShape(20.dp)
    Column(
        Modifier.padding(horizontal = 16.dp).fillMaxWidth().clip(shape)
            .background(Panel).border(0.5.dp, GlassBorder, shape)
            .padding(vertical = 12.dp),
    ) {
        if (tiles.any { it.favorite }) Row(Modifier.padding(start = 14.dp, bottom = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            androidx.compose.material3.Icon(androidx.compose.ui.res.painterResource(R.drawable.ds_heart), null, tint = Accent, modifier = Modifier.size(16.dp))
            Text(stringResource(R.string.drift_fav_title), color = TextHi, fontSize = 15.sp, fontWeight = FontWeight.Bold, modifier = Modifier.padding(start = 8.dp))
        }
        val rows = if (tiles.size > 1) 2 else 1
        androidx.compose.foundation.layout.BoxWithConstraints {
            // two and a bit columns on a phone: the cut tile says that the panel scrolls
            val tile = if (tiles.size > 4) minOf((maxWidth - 32.dp) / 2.25f, 200.dp) else (maxWidth - 32.dp) / 2
            LazyHorizontalGrid(
                rows = GridCells.Fixed(rows), modifier = Modifier.fillMaxWidth().height(if (rows == 2) 120.dp else 56.dp),
                contentPadding = PaddingValues(horizontal = 12.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                items(tiles.size, key = { tiles[it].key }) { FavoriteTile(tiles[it], Modifier.width(tile), actions) }
            }
        }
    }
}

@Composable
private fun FavoriteTile(t: HomeTile, modifier: Modifier, actions: HomeActions) {
    var menu by remember { mutableStateOf(false) }
    val (title, cover) = when (t) {
        is HomeTile.A -> t.album.name.orEmpty() to t.album.coverArtId
        is HomeTile.P -> t.playlist.name.orEmpty() to t.playlist.coverArtId
    }
    Box(modifier) {
        Row(
            Modifier.fillMaxWidth().height(56.dp).clip(RoundedCornerShape(10.dp))
                .background(ChipFill)
                .combinedClickable(onLongClick = { menu = true }) {
                    when (t) {
                        is HomeTile.A -> actions.openAlbum(t.album)
                        is HomeTile.P -> actions.openPlaylist(t.playlist)
                    }
                },
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Cover(cover, Modifier.size(56.dp))
            Text(
                title, color = TextHi, fontSize = 13.sp, fontWeight = FontWeight.SemiBold, lineHeight = 16.sp,
                maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f).padding(horizontal = 10.dp),
            )
            if (t.favorite) androidx.compose.material3.Icon(androidx.compose.ui.res.painterResource(R.drawable.ds_heart), null,
                tint = Accent, modifier = Modifier.padding(end = 8.dp).size(12.dp))
        }
        androidx.compose.material3.DropdownMenu(menu, onDismissRequest = { menu = false }, shape = RoundedCornerShape(14.dp), containerColor = DriftPalette.surface) {
            @Composable
            fun entry(@StringRes label: Int, action: () -> Unit) = androidx.compose.material3.DropdownMenuItem(
                text = { Text(stringResource(label), color = TextHi, fontSize = 15.sp) }, onClick = { menu = false; action() })
            entry(if (t.favorite) R.string.drift_fav_remove else R.string.drift_fav_add) { actions.favorite(t) }
            entry(R.string.drift_home_hide) { actions.removeFromHome(t) }
            entry(R.string.drift_home_more) {
                when (t) {
                    is HomeTile.A -> actions.albumMenu(t.album)
                    is HomeTile.P -> actions.playlistMenu(t.playlist)
                }
            }
        }
    }
}

@Composable
private fun HeroRadio(seed: Child, onPlay: () -> Unit) {
    Row(
        Modifier.padding(start = 16.dp, end = 16.dp, top = 28.dp).fillMaxWidth()
            .clip(RoundedCornerShape(16.dp)).background(DriftPalette.card).clickable(onClick = onPlay).padding(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Cover(seed.coverArtId, Modifier.size(76.dp).clip(RoundedCornerShape(10.dp)))
        Column(Modifier.weight(1f).padding(horizontal = 14.dp)) {
            Text("Drift Radio", color = TextLo, fontSize = 13.sp)
            Text(stringResource(R.string.drift_home_start_radio), color = TextHi, fontSize = 19.sp, fontWeight = FontWeight.Bold, lineHeight = 24.sp)
            Text(
                stringResource(R.string.drift_home_radio_from, seed.title ?: "?", seed.artist ?: ""), color = TextLo, fontSize = 13.sp,
                maxLines = 1, overflow = TextOverflow.Ellipsis,
            )
        }
        Box(Modifier.size(44.dp).clip(CircleShape).background(Accent), contentAlignment = Alignment.Center) {
            PlayGlyph(Color(com.eddyizm.tempus.helper.DriftAccent.onAccent()))
        }
    }
}

@Composable
private fun PlayGlyph(color: Color) {
    Canvas(Modifier.size(15.dp)) {
        val p = Path().apply {
            moveTo(size.width * 0.2f, 0f); lineTo(size.width, size.height / 2); lineTo(size.width * 0.2f, size.height); close()
        }
        drawPath(p, color)
    }
}

@Composable
private fun Section(title: String, subtitle: String?, onMore: (() -> Unit)? = null, content: @Composable () -> Unit) {
    Column(Modifier.padding(top = 30.dp)) {
        Row(
            Modifier.fillMaxWidth().then(if (onMore != null) Modifier.clickable(onClick = onMore) else Modifier)
                .padding(start = 16.dp, end = 16.dp, bottom = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(Modifier.weight(1f, fill = false)) {
                if (subtitle != null) Text(subtitle, color = TextLo, fontSize = 13.sp)
                Text(title, color = TextHi, fontSize = 22.sp, fontWeight = FontWeight.Bold, letterSpacing = (-0.3).sp)
            }
            if (onMore != null) {
                val more = stringResource(R.string.drift_home_show_all)
                Text("›", color = TextLo, fontSize = 26.sp, lineHeight = 26.sp, modifier = Modifier.padding(start = 8.dp).semantics { contentDescription = more })
            }
        }
        content()
    }
}

@kotlin.OptIn(ExperimentalGlideComposeApi::class)
@Composable
private fun Cover(id: String?, modifier: Modifier) {
    Box(modifier.background(DriftPalette.card)) {
        // shown until (or instead of) the cover: empty playlists have none
        androidx.compose.material3.Icon(androidx.compose.ui.res.painterResource(com.eddyizm.tempus.R.drawable.ds_note), null, tint = DriftPalette.textLo,
            modifier = Modifier.align(Alignment.Center).fillMaxSize(0.35f))
        if (id != null) GlideImage(
            model = CustomGlideRequest.createUrl(id, 300),
            contentDescription = null,
            contentScale = ContentScale.Crop,
            modifier = Modifier.fillMaxSize(),
        )
    }
}

@Composable
private fun AlbumCard(a: AlbumID3, onLongClick: () -> Unit, onClick: () -> Unit) {
    Column(Modifier.width(148.dp).combinedClickable(onLongClick = onLongClick, onClick = onClick)) {
        Cover(a.coverArtId, Modifier.size(148.dp).clip(RoundedCornerShape(10.dp)))
        Spacer(Modifier.height(8.dp))
        Text(a.name ?: "", color = TextHi, fontSize = 13.sp, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
        Text(
            listOfNotNull(a.artist, a.year.takeIf { it > 0 }?.toString()).joinToString(" · "),
            color = TextLo, fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
        )
    }
}

// computed at use: the accent can change while the app is running
private val mixColors get() = listOf(Accent, Cyan, Violet, Color(0xFFF59E0B), Color(0xFFF43F5E), Color(0xFF3B82F6))

@Composable
private fun MixCard(a: ArtistID3, onClick: () -> Unit) {
    Column(Modifier.width(156.dp).clickable(onClick = onClick)) {
        Box(Modifier.size(156.dp).clip(RoundedCornerShape(12.dp))) {
            Cover(a.coverArtId, Modifier.fillMaxSize())
        }
        Spacer(Modifier.height(8.dp))
        Text(a.name ?: "", color = TextHi, fontSize = 13.sp, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
        Text(stringResource(R.string.fixf_mix), color = TextLo, fontSize = 12.sp, maxLines = 1)
    }
}

@Composable
private fun ArtistBubble(a: ArtistID3, onClick: () -> Unit) {
    Column(Modifier.width(112.dp).clickable(onClick = onClick), horizontalAlignment = Alignment.CenterHorizontally) {
        Box(
            Modifier.size(112.dp).clip(CircleShape)
                .border(0.5.dp, GlassBorder, CircleShape),
        ) { Cover(a.coverArtId, Modifier.fillMaxSize()) }
        Spacer(Modifier.height(8.dp))
        Text(a.name ?: "", color = TextHi, fontSize = 13.sp, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

@Composable
private fun SongRow(s: Child, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().clickable(onClick = onClick).padding(vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Cover(s.coverArtId, Modifier.size(52.dp).clip(RoundedCornerShape(8.dp)))
        Column(Modifier.padding(start = 12.dp).weight(1f)) {
            Text(s.title ?: "", color = TextHi, fontSize = 15.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(s.artist ?: "", color = TextLo, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
    }
}


@Composable
private fun MadeForYouCard(p: Playlist, index: Int, onLongClick: () -> Unit, onClick: () -> Unit) {
    val c = mixColors[index.mod(mixColors.size)]
    val title = (p.name ?: "").removePrefix(com.eddyizm.tempus.helper.DriftMixes.PREFIX)
    Column(Modifier.width(156.dp).combinedClickable(onLongClick = onLongClick, onClick = onClick)) {
        Box(Modifier.size(156.dp).clip(RoundedCornerShape(12.dp))) {
            Cover(p.coverArtId, Modifier.fillMaxSize())
            Box(Modifier.fillMaxSize().background(Brush.verticalGradient(listOf(c.copy(alpha = .20f), Color(0xB3000000)))))
            Text(title, color = Color.White, fontSize = 19.sp, fontWeight = FontWeight.ExtraBold, lineHeight = 21.sp,
                modifier = Modifier.align(Alignment.BottomStart).padding(10.dp))
        }
        Spacer(Modifier.height(8.dp))
        Text(pluralStringResource(R.plurals.lite_tracks, p.songCount, p.songCount), color = TextLo, fontSize = 12.sp, maxLines = 1)
    }
}

@kotlin.OptIn(ExperimentalGlideComposeApi::class)
@Composable
private fun MissingCard(rel: com.eddyizm.tempus.helper.DriftMixes.MissingRelease, asked: Boolean, onOpen: () -> Unit, onDownload: () -> Unit) {
    Column(Modifier.width(148.dp).clickable(onClick = onOpen)) {
        Box(Modifier.size(148.dp).clip(RoundedCornerShape(8.dp)).background(DriftPalette.card)) {
            if (rel.cover != null) GlideImage(rel.cover, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
            // the 48 dp target grows towards the inside of the cover, the chip stays in its corner
            Box(
                Modifier.align(Alignment.BottomEnd).sizeIn(minWidth = 48.dp, minHeight = 48.dp).clip(RoundedCornerShape(12.dp))
                    .clickable(enabled = !asked, role = Role.Button, onClick = onDownload),
                contentAlignment = Alignment.BottomEnd,
            ) {
                Box(
                    Modifier.padding(6.dp).clip(RoundedCornerShape(50))
                        .background(if (asked) Accent else Color(0xE6000000))
                        .border(1.dp, Accent, RoundedCornerShape(50))
                        .padding(horizontal = 10.dp, vertical = 4.dp),
                ) { Text(stringResource(if (asked) R.string.drift_home_requested else R.string.lite_download), color = if (asked) Color.Black else Accent, fontSize = 12.sp, fontWeight = FontWeight.Bold) }
            }
        }
        Spacer(Modifier.height(8.dp))
        Text(rel.title, color = TextHi, fontSize = 13.sp, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
        Text("${rel.artist} · ${rel.date}", color = TextLo, fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}
