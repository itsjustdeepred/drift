package com.eddyizm.tempus.ui.dialog

import androidx.annotation.StringRes
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material3.Icon
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.livedata.observeAsState
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.ComposeView
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.edit
import androidx.lifecycle.LiveData
import com.bumptech.glide.integration.compose.ExperimentalGlideComposeApi
import com.bumptech.glide.integration.compose.GlideImage
import com.eddyizm.tempus.App
import com.eddyizm.tempus.R
import com.eddyizm.tempus.glide.CustomGlideRequest
import com.eddyizm.tempus.helper.DriftAccent
import com.eddyizm.tempus.helper.TextMatch
import com.eddyizm.tempus.repository.PlaylistRepository
import com.eddyizm.tempus.subsonic.models.Playlist
import com.eddyizm.tempus.ui.components.DriftGlyphButton
import com.eddyizm.tempus.ui.components.DriftPalette
import com.eddyizm.tempus.ui.components.ReorderState
import com.eddyizm.tempus.ui.components.rememberReorderState
import com.eddyizm.tempus.ui.components.reorderable
import com.eddyizm.tempus.ui.fragment.LibraryOrder
import com.eddyizm.tempus.util.MusicUtil

/** How the playlists are sorted in "Add to a playlist". MINE is the order of the Library. */
internal enum class PickerSort(@StringRes val label: Int) {
    MINE(R.string.drift_picker_sort_mine), RECENT(R.string.drift_picker_sort_recent), NAME(R.string.drift_picker_sort_name);

    companion object {
        private const val PREF = "drift_picker_sort"
        fun saved(): PickerSort = App.getInstance().preferences.getString(PREF, null).let { s -> entries.firstOrNull { it.name == s } } ?: MINE
        fun save(sort: PickerSort) = App.getInstance().preferences.edit { putString(PREF, sort.name) }
    }
}

internal fun pickerSorted(list: List<Playlist>, sort: PickerSort, favorites: Set<String>, order: List<String>): List<Playlist> = when (sort) {
    PickerSort.MINE -> LibraryOrder.sort(list, favorites, order)
    PickerSort.RECENT -> list.sortedByDescending { it.changed?.time ?: 0L }
    PickerSort.NAME -> list.sortedWith(compareBy(java.text.Collator.getInstance()) { it.name.orEmpty() })
}

/** Playlists whose name has every word typed, in any order; accents and case do not matter. */
internal fun pickerFiltered(list: List<Playlist>, query: String): List<Playlist> {
    if (query.isBlank()) return list
    val words = TextMatch.norm(query).split(' ')
    return list.filter { p -> TextMatch.norm(p.name.orEmpty()).let { name -> words.all { it in name } } }
}

/** Entry point for the dialog, which is in Java. */
internal object PlaylistPickerList {
    @JvmStatic
    fun attach(view: ComposeView, playlists: LiveData<List<Playlist>>, onPick: java.util.function.Consumer<Playlist>,
               onCreate: Runnable, onPublic: java.util.function.Consumer<Boolean>) {
        view.setContent { PickerScreen(playlists, { onPick.accept(it) }, { onCreate.run() }, { onPublic.accept(it) }) }
    }
}

@Composable
private fun PickerScreen(source: LiveData<List<Playlist>>, onPick: (Playlist) -> Unit, onCreate: () -> Unit, onPublic: (Boolean) -> Unit) {
    val all by source.observeAsState()
    val pinnedRows by remember { PlaylistRepository().pinnedPlaylists }.observeAsState()
    val pinned = pinnedRows.orEmpty().map { it.playlistId }.toSet()
    var sort by remember { mutableStateOf(PickerSort.saved()) }
    var query by rememberSaveable { mutableStateOf("") }
    var public by rememberSaveable { mutableStateOf(false) }
    val sorted = remember { mutableStateListOf<Playlist>() }
    val listState = rememberLazyListState()
    val draggable = sort == PickerSort.MINE && query.isBlank()
    val reorder = rememberReorderState(listState,
        canMove = { k -> sorted.any { it.id == k } },
        onMove = { from, to ->
            val i = sorted.indexOfFirst { it.id == from }
            val j = sorted.indexOfFirst { it.id == to }
            if (i >= 0 && j >= 0) sorted.add(j, sorted.removeAt(i))
        },
        onDone = { LibraryOrder.saveOrder(sorted.map { it.id }) })
    LaunchedEffect(all, pinned, sort) {
        // the refresh from the server can land during a drag: the row under the finger stays where it is
        if (reorder.dragging != null) return@LaunchedEffect
        val next = pickerSorted(all.orEmpty(), sort, pinned, LibraryOrder.order())
        sorted.clear(); sorted.addAll(next)
    }
    val shown = pickerFiltered(sorted, query)

    Column(Modifier.fillMaxSize().clip(RoundedCornerShape(topStart = 24.dp, topEnd = 24.dp)).background(DriftPalette.sheet).navigationBarsPadding().imePadding()) {
        Box(Modifier.align(Alignment.CenterHorizontally).padding(top = 10.dp).size(36.dp, 4.dp).clip(RoundedCornerShape(50)).background(DriftPalette.textLo.copy(alpha = 0.4f)))
        Text(stringResource(R.string.playlist_chooser_dialog_title), color = DriftPalette.text, fontSize = 20.sp, fontWeight = FontWeight.Bold,
            modifier = Modifier.padding(horizontal = 20.dp, vertical = 14.dp))
        Row(Modifier.fillMaxWidth().padding(horizontal = 20.dp).clip(RoundedCornerShape(10.dp)).background(DriftPalette.cardHi).padding(start = 12.dp),
            verticalAlignment = Alignment.CenterVertically) {
            Icon(painterResource(R.drawable.ic_search), null, tint = DriftPalette.textLo, modifier = Modifier.size(20.dp))
            Box(Modifier.weight(1f).padding(horizontal = 10.dp, vertical = 13.dp)) {
                if (query.isEmpty()) Text(stringResource(R.string.drift_picker_search), color = DriftPalette.textLo, fontSize = 15.sp)
                BasicTextField(query, { query = it }, Modifier.fillMaxWidth(), singleLine = true,
                    textStyle = TextStyle(color = DriftPalette.text, fontSize = 15.sp), cursorBrush = SolidColor(DriftPalette.text))
            }
            if (query.isNotEmpty()) DriftGlyphButton("✕", stringResource(R.string.lite_clear), DriftPalette.text, 16.sp) { query = "" }
        }
        LazyRow(contentPadding = PaddingValues(horizontal = 20.dp, vertical = 10.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            items(PickerSort.entries.toList()) { s ->
                val on = s == sort
                Text(stringResource(s.label), color = if (on) DriftPalette.bg else DriftPalette.text, fontSize = 13.sp, fontWeight = FontWeight.Medium,
                    modifier = Modifier.clip(RoundedCornerShape(50)).background(if (on) DriftPalette.text else DriftPalette.cardHi)
                        .selectable(selected = on, role = Role.RadioButton) { sort = s; PickerSort.save(s); listState.requestScrollToItem(0) }
                        .padding(horizontal = 14.dp, vertical = 8.dp))
            }
        }
        if (shown.isEmpty() && query.isNotBlank()) Text(stringResource(R.string.drift_picker_no_match), color = DriftPalette.textLo, fontSize = 14.sp,
            modifier = Modifier.padding(horizontal = 20.dp, vertical = 16.dp))
        LazyColumn(Modifier.fillMaxWidth().weight(1f), state = listState) {
            if (query.isBlank()) item(key = "new") { NewPlaylistRow(onCreate) }
            items(shown, key = { it.id }) { p ->
                Box((if (draggable) Modifier.reorderable(reorder, p.id) else Modifier)
                    .then(if (reorder.dragging == p.id) Modifier.background(DriftPalette.raised) else Modifier)) {
                    PickerRow(p, if (draggable) Modifier.dragHandle(reorder, p.id) else null) { onPick(p) }
                }
            }
        }
        Row(Modifier.fillMaxWidth().toggleable(public, role = Role.Switch) { public = it; onPublic(it) }.padding(horizontal = 20.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically) {
            Text(stringResource(R.string.playlist_chooser_dialog_visibility_switch_label), color = DriftPalette.textLo, fontSize = 14.sp, modifier = Modifier.weight(1f))
            Switch(public, null, colors = SwitchDefaults.colors(
                checkedTrackColor = DriftAccent.compose, checkedThumbColor = Color(DriftAccent.onAccent()),
                uncheckedTrackColor = DriftPalette.cardHi, uncheckedThumbColor = DriftPalette.textLo, uncheckedBorderColor = DriftPalette.textLo))
        }
    }
}

/** The handle drags at once, without the long press the rest of the row needs. */
private fun Modifier.dragHandle(state: ReorderState, key: Any): Modifier = pointerInput(key) {
    detectVerticalDragGestures(
        onDragStart = { state.start(key) },
        onVerticalDrag = { change, dy -> change.consume(); if (state.dragging == key) state.drag(dy) },
        onDragEnd = { state.end(key) },
        onDragCancel = { state.end(key) },
    )
}

@Composable
private fun NewPlaylistRow(onClick: () -> Unit) {
    Row(Modifier.fillMaxWidth().clickable(onClick = onClick).padding(horizontal = 20.dp, vertical = 7.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(48.dp).clip(RoundedCornerShape(6.dp)).background(DriftAccent.compose), contentAlignment = Alignment.Center) {
            Icon(painterResource(R.drawable.ic_add), null, tint = Color(DriftAccent.onAccent()), modifier = Modifier.size(24.dp))
        }
        Text(stringResource(R.string.lite_new_playlist), color = DriftPalette.text, fontSize = 16.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(start = 12.dp))
    }
}

@kotlin.OptIn(ExperimentalGlideComposeApi::class)
@Composable
private fun PickerRow(p: Playlist, handle: Modifier?, onClick: () -> Unit) {
    Row(Modifier.fillMaxWidth().clickable(onClick = onClick).padding(horizontal = 20.dp, vertical = 7.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(48.dp).clip(RoundedCornerShape(6.dp)).background(DriftPalette.card), contentAlignment = Alignment.Center) {
            Icon(painterResource(R.drawable.ic_playlist), null, tint = DriftPalette.textLo, modifier = Modifier.size(22.dp))
            p.coverArtId?.let { GlideImage(CustomGlideRequest.createUrl(it, 200), null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop) }
        }
        Column(Modifier.weight(1f).padding(start = 12.dp)) {
            Text(p.name.orEmpty(), color = DriftPalette.text, fontSize = 16.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(stringResource(R.string.playlist_counted_tracks, p.songCount, MusicUtil.getReadableDurationString(p.duration, false)),
                color = DriftPalette.textLo, fontSize = 13.sp, maxLines = 1)
        }
        if (handle != null) Box(handle.size(48.dp), contentAlignment = Alignment.CenterEnd) {
            Icon(painterResource(R.drawable.ic_drag_handle), stringResource(R.string.lite_reorder), tint = DriftPalette.textLo, modifier = Modifier.size(22.dp))
        }
    }
}
