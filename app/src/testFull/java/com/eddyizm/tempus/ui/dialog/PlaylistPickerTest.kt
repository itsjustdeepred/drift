package com.eddyizm.tempus.ui.dialog

import com.eddyizm.tempus.subsonic.models.Playlist
import org.junit.Assert.assertEquals
import org.junit.Test
import java.util.Date

class PlaylistPickerTest {
    private fun p(id: String, name: String, changed: Long) = Playlist(id).apply { this.name = name; this.changed = Date(changed) }
    private val list = listOf(p("1", "Rock anni 80", 10), p("2", "Caffè e jazz", 30), p("3", "allenamento", 20))
    private fun ids(l: List<Playlist>) = l.map { it.id }

    @Test
    fun mineIsTheOrderOfTheLibrary() =
        assertEquals(listOf("3", "1", "2"), ids(pickerSorted(list, PickerSort.MINE, emptySet(), listOf("3", "1", "2"))))

    @Test
    fun recentAndName() {
        assertEquals(listOf("2", "3", "1"), ids(pickerSorted(list, PickerSort.RECENT, emptySet(), listOf("3", "1", "2"))))
        assertEquals(listOf("3", "2", "1"), ids(pickerSorted(list, PickerSort.NAME, emptySet(), emptyList())))
    }

    @Test
    fun filterIgnoresAccentsCaseAndWordOrder() {
        assertEquals(listOf("2"), ids(pickerFiltered(list, "CAFFE")))
        assertEquals(listOf("1"), ids(pickerFiltered(list, "80 rock")))
        assertEquals(listOf("1", "2", "3"), ids(pickerFiltered(list, "  ")))
        assertEquals(emptyList<String>(), ids(pickerFiltered(list, "metal")))
    }
}
