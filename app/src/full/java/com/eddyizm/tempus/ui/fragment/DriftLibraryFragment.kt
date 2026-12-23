package com.eddyizm.tempus.ui.fragment

import com.eddyizm.tempus.ui.components.DriftPalette
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import androidx.annotation.StringRes
import androidx.compose.foundation.background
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
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.material3.minimumInteractiveComponentSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.livedata.observeAsState
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.ComposeView
import androidx.compose.ui.platform.ViewCompositionStrategy
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.fragment.app.Fragment
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.repeatOnLifecycle
import androidx.navigation.fragment.NavHostFragment
import com.bumptech.glide.integration.compose.ExperimentalGlideComposeApi
import com.bumptech.glide.integration.compose.GlideImage
import com.eddyizm.tempus.App
import com.eddyizm.tempus.R
import com.eddyizm.tempus.glide.CustomGlideRequest
import com.eddyizm.tempus.subsonic.models.AlbumID3
import com.eddyizm.tempus.subsonic.models.ArtistID3
import com.eddyizm.tempus.subsonic.models.Playlist
import com.eddyizm.tempus.ui.activity.MainActivity
import com.eddyizm.tempus.ui.components.DriftErrorNote
import com.eddyizm.tempus.ui.components.rememberReorderState
import com.eddyizm.tempus.ui.components.reorderable
import com.eddyizm.tempus.ui.components.DriftGlyphButton
import com.eddyizm.tempus.util.Constants
import com.eddyizm.tempus.util.Preferences
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * Drift: Your library. Pill filters, playlists reordered by long-pressing (the order stays on the phone: Subsonic has no playlist order).
 */
class DriftLibraryFragment : Fragment() {

    override fun onCreateView(inflater: LayoutInflater, container: ViewGroup?, savedInstanceState: Bundle?): View =
        ComposeView(requireContext()).apply {
            setViewCompositionStrategy(ViewCompositionStrategy.DisposeOnViewTreeLifecycleDestroyed)
            setContent {
                LibraryScreen(
                    openPlaylist = { nav(R.id.playlistPageFragment, Bundle().apply { putParcelable(Constants.PLAYLIST_OBJECT, it) }) },
                    openAlbum = { nav(R.id.albumPageFragment, Bundle().apply { putParcelable(Constants.ALBUM_OBJECT, it) }) },
                    albumMenu = { nav(R.id.albumBottomSheetDialog, Bundle().apply { putParcelable(Constants.ALBUM_OBJECT, it.strippedForNav()) }) },
                    openArtist = { nav(R.id.artistPageFragment, Bundle().apply { putParcelable(Constants.ARTIST_OBJECT, it) }) },
                    openOffline = { nav(R.id.downloadFragment, Bundle()) },
                    // Drift: hearted songs (Navidrome favorites)
                    openLiked = { nav(R.id.songListPageFragment, Bundle().apply { putString(Constants.MEDIA_STARRED, Constants.MEDIA_STARRED) }) },
                    openFollowed = { e -> nav(R.id.driftSpotifyPlaylistFragment, DriftSpotifyPlaylistFragment.args(e.id, e.name, e.cover)) },
                    openSettings = { nav(R.id.settingsFragment, Bundle()) },
                    openMenu = { nav(R.id.playlistRowBottomSheetDialog, Bundle().apply { putParcelable(Constants.PLAYLIST_OBJECT, it) }) },
                )
            }
        }

    override fun onStart() {
        super.onStart()
        (activity as? MainActivity)?.let {
            it.setBottomNavigationBarVisibility(true)
            it.setBottomSheetVisibility(true)
        }
    }

    private fun nav(dest: Int, b: Bundle) = NavHostFragment.findNavController(this).navigate(dest, b)
}

// ------------------------------------------------------------------ local order

internal object LibraryOrder {
    private const val ORDER = "drift_playlist_order"
    private val prefs get() = App.getInstance().preferences

    fun order(): List<String> = prefs.getString(ORDER, "")!!.split(',').filter { it.isNotBlank() }
    fun saveOrder(ids: List<String>) = prefs.edit().putString(ORDER, ids.joinToString(",")).apply()

    /** The order made by hand, new playlists above it. Until there is one: the Home favorites, then the most recent. */
    fun apply(list: List<Playlist>, favorites: Set<String>): List<Playlist> = sort(list, favorites, order())

    internal fun sort(list: List<Playlist>, favorites: Set<String>, order: List<String>): List<Playlist> {
        val pos = order.withIndex().associate { it.value to it.index }
        return list.sortedWith(
            compareBy<Playlist> { if (order.isNotEmpty() || it.id in favorites) 0 else 1 }
                .thenBy { pos[it.id] ?: -1 }
                .thenByDescending { it.changed?.time ?: 0L }
        )
    }
}

private enum class LibFilter(@StringRes val label: Int) { LIKED(R.string.drift_lib_filter_liked), PLAYLIST(R.string.lite_playlists), FOLLOWED(R.string.drift_group_followed), ALBUM(R.string.lite_albums), ARTIST(R.string.lite_artists), OFFLINE(R.string.drift_lib_filter_downloaded) }

private val LBg get() = DriftPalette.bg
private val LAccent get() = com.eddyizm.tempus.helper.DriftAccent.compose
private val LHi get() = DriftPalette.text
private val LLo get() = DriftPalette.textLo

/** A failed answer is an error, not an empty list. */
private fun retrofit2.Response<com.eddyizm.tempus.subsonic.base.ApiResponse>.checked() = com.eddyizm.tempus.helper.ServerPlaylists.checked(this)

/** runCatching for suspending work: cancellation is rethrown, never turned into a failure. */
private inline fun <T> catching(block: () -> T): Result<T> =
    try { Result.success(block()) } catch (e: CancellationException) { throw e } catch (e: Exception) { Result.failure(e) }

private fun loadPlaylists(): List<Playlist> =
    App.getSubsonicClientInstance(false).playlistClient.playlists.execute().checked().body()?.subsonicResponse?.playlists?.playlists.orEmpty()

private const val ALBUM_PAGE = 200

/** "recent" has only the albums played at least once: the others follow, in alphabetical order. */
private val ALBUM_LISTS = listOf("recent", "alphabeticalByName")

private fun loadAlbums(type: String, offset: Int): List<AlbumID3> =
    App.getSubsonicClientInstance(false).albumSongListClient.getAlbumList2(type, ALBUM_PAGE, offset, null, null).execute().checked()
        .body()?.subsonicResponse?.albumList2?.albums.orEmpty()

private fun loadArtists(): List<ArtistID3> =
    App.getSubsonicClientInstance(false).browsingClient.artists.execute().checked().body()?.subsonicResponse?.artists?.indices
        .orEmpty().flatMap { it.artists.orEmpty() }

@kotlin.OptIn(com.bumptech.glide.integration.compose.ExperimentalGlideComposeApi::class)
@Composable
private fun LibraryScreen(
    openPlaylist: (Playlist) -> Unit,
    openAlbum: (AlbumID3) -> Unit,
    albumMenu: (AlbumID3) -> Unit,
    openArtist: (ArtistID3) -> Unit,
    openOffline: () -> Unit,
    openLiked: () -> Unit,
    openFollowed: (com.eddyizm.tempus.helper.DriftSpotify.Entry) -> Unit,
    openSettings: () -> Unit,
    openMenu: (Playlist) -> Unit,
) {
    var filter by rememberSaveable { mutableStateOf(LibFilter.PLAYLIST) }
    val playlists = remember { mutableStateListOf<Playlist>() }
    val playlistRepo = remember { com.eddyizm.tempus.repository.PlaylistRepository() }
    val pinnedRows by remember { playlistRepo.pinnedPlaylists }
        .observeAsState(emptyList())
    val pinned = pinnedRows.orEmpty().map { it.playlistId }.toSet()
    val pinnedNow by rememberUpdatedState(pinned)
    LaunchedEffect(pinned) {
        val sorted = LibraryOrder.apply(playlists.toList(), pinned)
        playlists.clear(); playlists.addAll(sorted)
    }
    var albums by remember { mutableStateOf<List<AlbumID3>>(emptyList()) }
    // the next page to read (list in ALBUM_LISTS, offset): another chip or a failed page stops the reading halfway
    var albumPage by remember { mutableStateOf(0 to 0) }
    var artists by remember { mutableStateOf<List<ArtistID3>>(emptyList()) }
    var error by remember { mutableStateOf<String?>(null) }
    var playlistsLoaded by remember { mutableStateOf(false) }
    var followed by remember { mutableStateOf<List<com.eddyizm.tempus.helper.DriftSpotify.Followed>?>(null) }

    // which list (albums or artists) failed to load, and a counter to try again
    var listError by remember { mutableStateOf<LibFilter?>(null) }
    var listRetry by remember { mutableIntStateOf(0) }

    // Playlists are read again every time the screen comes back to the foreground and after every playlist
    // change (delete, rename, create): the row menu is a dialog, so closing it does not resume the fragment.
    var playlistChanges by remember { mutableIntStateOf(0) }
    val lifecycleOwner = androidx.lifecycle.compose.LocalLifecycleOwner.current
    DisposableEffect(lifecycleOwner) {
        // the trigger keeps its last value: skip the one delivered while subscribing
        var armed = false
        val observer = androidx.lifecycle.Observer<Boolean> { if (armed) playlistChanges++ }
        playlistRepo.playlistUpdateTrigger.observe(lifecycleOwner, observer)
        armed = true
        onDispose { playlistRepo.playlistUpdateTrigger.removeObserver(observer) }
    }
    LaunchedEffect(lifecycleOwner, playlistChanges) {
        lifecycleOwner.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            catching { withContext(Dispatchers.IO) { loadPlaylists() } }
                .onSuccess { playlists.clear(); playlists.addAll(LibraryOrder.apply(it, pinnedNow)); playlistsLoaded = true; error = null }
                .onFailure { error = it.message }
        }
    }
    LaunchedEffect(filter, listRetry) {
        if (filter == LibFilter.ALBUM) {
            if (albums.isEmpty()) albumPage = 0 to 0
            catching {
                // the whole library, one page after the other: the first page shows at once, the rest fills in
                while (albumPage.first < ALBUM_LISTS.size) {
                    val (list, offset) = albumPage
                    val page = withContext(Dispatchers.IO) { loadAlbums(ALBUM_LISTS[list], offset) }
                    albums = (albums + page).distinctBy { it.id }
                    listError = null
                    albumPage = if (page.size < ALBUM_PAGE || offset + ALBUM_PAGE >= 20_000) list + 1 to 0 else list to offset + ALBUM_PAGE
                }
            }.onFailure { listError = LibFilter.ALBUM }
        }
        if (filter == LibFilter.ARTIST && artists.isEmpty())
            catching { withContext(Dispatchers.IO) { loadArtists() } }
                .onSuccess { artists = it; listError = null }.onFailure { listError = LibFilter.ARTIST }
        if (filter == LibFilter.OFFLINE) { filter = LibFilter.PLAYLIST; openOffline() }
        if (filter == LibFilter.LIKED) { filter = LibFilter.PLAYLIST; openLiked() }
        if (filter == LibFilter.FOLLOWED)
            followed = withContext(Dispatchers.IO) { com.eddyizm.tempus.helper.DriftSpotify.followed() } ?: emptyList()
    }

    Column(Modifier.fillMaxSize().background(LBg)) {
        // header
        Row(Modifier.statusBarsPadding().padding(start = 16.dp, end = 16.dp, top = 12.dp), verticalAlignment = Alignment.CenterVertically) {
            val name = Preferences.getUser() ?: "?"
            val settingsLabel = stringResource(R.string.lite_settings)
            Box(
                Modifier.minimumInteractiveComponentSize().size(36.dp).clip(CircleShape).background(DriftPalette.cardHi)
                    .clickable(role = Role.Button, onClick = openSettings)
                    .clearAndSetSemantics { contentDescription = settingsLabel },
                contentAlignment = Alignment.Center,
            ) {
                Text(name.take(1).uppercase(), color = LHi, fontWeight = FontWeight.SemiBold, fontSize = 15.sp)
            }
            Text(stringResource(R.string.drift_lib_title), color = LHi, fontSize = 28.sp, fontWeight = FontWeight.Bold, letterSpacing = (-0.4).sp, modifier = Modifier.padding(start = 12.dp))
        }
        LazyRow(
            contentPadding = PaddingValues(horizontal = 16.dp, vertical = 14.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            items(LibFilter.entries.toList()) { f ->
                val sel = f == filter
                Box(
                    Modifier.clip(RoundedCornerShape(50)).background(if (sel) LHi else DriftPalette.card)
                        .selectable(selected = sel, role = Role.Tab) { filter = f }.padding(horizontal = 16.dp, vertical = 8.dp),
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        // Liked: a drawn heart, not the emoji
                        if (f == LibFilter.LIKED) androidx.compose.material3.Icon(androidx.compose.ui.res.painterResource(R.drawable.ds_heart), null,
                            tint = Color(0xFFFF4D6D), modifier = Modifier.padding(end = 6.dp).size(16.dp))
                        Text(stringResource(f.label), color = if (sel) LBg else LHi, fontSize = 14.sp, fontWeight = FontWeight.Medium)
                    }
                }
            }
        }

        when (filter) {
            LibFilter.PLAYLIST, LibFilter.OFFLINE, LibFilter.LIKED -> {
                Text(
                    if (error != null) stringResource(R.string.drift_error_detail, error.orEmpty()) else "",
                    color = LLo, fontSize = 12.sp, modifier = Modifier.padding(start = 16.dp, bottom = 6.dp),
                )
                // the server has no playlists yet: say so instead of an empty page
                if (playlistsLoaded && playlists.isEmpty()) Text(stringResource(R.string.lite_no_playlists),
                    color = LLo, fontSize = 14.sp, modifier = Modifier.padding(16.dp))
                ReorderablePlaylists(
                    playlists, pinned,
                    onOpen = openPlaylist,
                    onTogglePin = openMenu,
                    onReordered = { LibraryOrder.saveOrder(playlists.map { it.id }) },
                )
            }
            LibFilter.FOLLOWED -> LazyColumn(contentPadding = PaddingValues(bottom = com.eddyizm.tempus.ui.components.DriftDimens.bottomBar)) {
                val list = followed
                if (list == null) item { com.eddyizm.tempus.ui.components.DriftLoader(Modifier.fillMaxWidth().height(420.dp)) }
                else if (list.isEmpty()) item {
                    Text(stringResource(R.string.drift_lib_no_followed),
                        color = LLo, fontSize = 14.sp, modifier = Modifier.padding(16.dp))
                }
                items(list.orEmpty()) { f ->
                    Row(Modifier.fillMaxWidth().clickable { openFollowed(f.entry) }.padding(horizontal = 16.dp, vertical = 7.dp),
                        verticalAlignment = Alignment.CenterVertically) {
                        Box(Modifier.size(64.dp).clip(RoundedCornerShape(8.dp)).background(DriftPalette.card)) {
                            androidx.compose.material3.Icon(androidx.compose.ui.res.painterResource(com.eddyizm.tempus.R.drawable.ic_playlist), null, tint = DriftPalette.textLo, modifier = Modifier.align(Alignment.Center).size(28.dp))
                            f.entry.cover?.let { GlideImage(it, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop) }
                        }
                        Column(Modifier.weight(1f).padding(start = 12.dp)) {
                            Text(f.entry.name, color = LHi, fontSize = 16.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            Text(stringResource(R.string.drift_lib_followed_in_library, f.inLibrary, f.entry.count) + (if (f.hasNew) stringResource(R.string.drift_lib_followed_new, f.lastNew) else ""),
                                color = if (f.hasNew) LAccent else LLo, fontSize = 13.sp, maxLines = 1)
                        }
                        if (f.hasNew) Box(Modifier.size(10.dp).clip(CircleShape).background(LAccent))
                    }
                }
            }
            LibFilter.ALBUM -> LazyColumn(contentPadding = PaddingValues(bottom = com.eddyizm.tempus.ui.components.DriftDimens.bottomBar)) {
                items(albums) { a ->
                    Row2(cover = a.coverArtId, title = a.name ?: "", sub = stringResource(R.string.lite_album) + " · ${a.artist ?: ""}", round = false, onLongClick = { albumMenu(a) }) { openAlbum(a) }
                }
                // after the albums already read, where the list stops
                if (listError == LibFilter.ALBUM) item { DriftErrorNote(stringResource(R.string.fixf_list_load_failed)) { listRetry++ } }
            }
            LibFilter.ARTIST -> LazyColumn(contentPadding = PaddingValues(bottom = com.eddyizm.tempus.ui.components.DriftDimens.bottomBar)) {
                if (listError == LibFilter.ARTIST) item { DriftErrorNote(stringResource(R.string.fixf_list_load_failed)) { listRetry++ } }
                items(artists) { a ->
                    Row2(cover = a.coverArtId, title = a.name ?: "", sub = stringResource(R.string.lite_artist), round = true) { openArtist(a) }
                }
            }
        }
    }
}

@Composable
private fun ReorderablePlaylists(
    items: MutableList<Playlist>,
    pinned: Set<String>,
    onOpen: (Playlist) -> Unit,
    onTogglePin: (Playlist) -> Unit,
    onReordered: () -> Unit,
) {
    val listState = rememberLazyListState()
    val reorder = rememberReorderState(listState,
        canMove = { k -> items.any { it.id == k } },
        onMove = { from, to ->
            val i = items.indexOfFirst { it.id == from }
            val j = items.indexOfFirst { it.id == to }
            if (i >= 0 && j >= 0) items.add(j, items.removeAt(i))
        },
        onDone = onReordered)

    LazyColumn(
        state = listState,
        contentPadding = PaddingValues(bottom = com.eddyizm.tempus.ui.components.DriftDimens.bottomBar),
        modifier = Modifier.fillMaxSize(),
    ) {
        itemsIndexed(items, key = { _, p -> p.id }) { _, p ->
            Box(Modifier.reorderable(reorder, p.id).then(if (reorder.dragging == p.id) Modifier.background(DriftPalette.raised) else Modifier)) {
                PlaylistRow(p, p.id in pinned, onClick = { onOpen(p) }, onMenu = { onTogglePin(p) })
            }
        }
    }
}

@kotlin.OptIn(ExperimentalGlideComposeApi::class)
@Composable
private fun PlaylistRow(p: Playlist, isPinned: Boolean, onClick: () -> Unit, onMenu: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().clickable(onClick = onClick).padding(horizontal = 16.dp, vertical = 7.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(Modifier.size(64.dp).clip(RoundedCornerShape(8.dp)).background(DriftPalette.card)) {
            androidx.compose.material3.Icon(androidx.compose.ui.res.painterResource(com.eddyizm.tempus.R.drawable.ic_playlist), null, tint = DriftPalette.textLo, modifier = Modifier.align(Alignment.Center).size(28.dp))
            p.coverArtId?.let {
                GlideImage(CustomGlideRequest.createUrl(it, 300), null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
            }
        }
        Column(Modifier.weight(1f).padding(start = 12.dp)) {
            Text(p.name ?: "", color = LHi, fontSize = 16.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Row(verticalAlignment = Alignment.CenterVertically) {
                if (isPinned) {
                    androidx.compose.material3.Icon(androidx.compose.ui.res.painterResource(R.drawable.ds_heart), null, tint = LAccent, modifier = Modifier.size(12.dp))
                    Spacer(Modifier.width(4.dp))
                }
                Text(stringResource(R.string.fixf_playlist) + " · " + pluralStringResource(R.plurals.lite_tracks, p.songCount, p.songCount) + (p.owner?.let { " · $it" } ?: ""), color = LLo, fontSize = 13.sp,
                    maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
        DriftGlyphButton("⋮", stringResource(R.string.content_description_more_options), if (isPinned) LAccent else LLo, 22.sp, onClick = onMenu)
    }
}

@kotlin.OptIn(ExperimentalGlideComposeApi::class)
@Composable
private fun Row2(cover: String?, title: String, sub: String, round: Boolean, onLongClick: (() -> Unit)? = null, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().combinedClickable(onLongClick = onLongClick, onClick = onClick).padding(horizontal = 16.dp, vertical = 7.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        val shape = if (round) CircleShape else RoundedCornerShape(8.dp)
        Box(Modifier.size(64.dp).clip(shape).background(DriftPalette.card)) {
            androidx.compose.material3.Icon(androidx.compose.ui.res.painterResource(if (round) com.eddyizm.tempus.R.drawable.ds_person else com.eddyizm.tempus.R.drawable.ds_album), null,
                tint = DriftPalette.textLo, modifier = Modifier.align(Alignment.Center).size(28.dp))
            cover?.let { GlideImage(CustomGlideRequest.createUrl(it, 300), null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop) }
        }
        Column(Modifier.weight(1f).padding(start = 12.dp)) {
            Text(title, color = LHi, fontSize = 16.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(sub, color = LLo, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
    }
}
