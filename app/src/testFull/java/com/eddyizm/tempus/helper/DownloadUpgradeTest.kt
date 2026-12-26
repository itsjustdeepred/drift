package com.eddyizm.tempus.helper

import com.eddyizm.tempus.subsonic.models.Child
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class DownloadUpgradeTest {
    private fun song(title: String = "Yellow", artist: String = "Coldplay", seconds: Int = 266, suffix: String = "flac", path: String? = null) =
        Child("1").apply { this.title = title; this.artist = artist; duration = seconds; this.suffix = suffix; this.path = path }

    @Test
    fun aYouTubeCopyIsRecognisedEvenWhenConverted() {
        assertTrue(DownloadUpgrade.isYouTubeCopy(song(suffix = "opus", path = "Singles/A/A - B.opus")))
        assertTrue("saved as mp3", DownloadUpgrade.isYouTubeCopy(song(suffix = "mp3", path = "Singles/A/A - B.opus")))
        assertTrue("no path from the server", DownloadUpgrade.isYouTubeCopy(song(suffix = "opus")))
    }

    @Test
    fun otherDownloadsAreLeftAlone() {
        assertFalse("already replaced, the server keeps both", DownloadUpgrade.isYouTubeCopy(song(suffix = "flac", path = "Singles/A/A - B.opus")))
        assertFalse("converted from flac on purpose", DownloadUpgrade.isYouTubeCopy(song(suffix = "mp3", path = "A/01 - B.flac")))
        assertFalse(DownloadUpgrade.isYouTubeCopy(song(suffix = "mp3", path = "A/01 - B.mp3")))
    }

    @Test
    fun aCopyConvertedFromLosslessIsToldApart() {
        assertTrue(DownloadUpgrade.isConvertedCopy(song(suffix = "mp3", path = "A/01 - B.flac")))
        assertFalse("the original itself", DownloadUpgrade.isConvertedCopy(song(suffix = "flac", path = "A/01 - B.flac")))
        assertFalse("nothing better to go back to", DownloadUpgrade.isConvertedCopy(song(suffix = "mp3", path = "A/01 - B.mp3")))
    }

    @Test
    fun onlyTheSameRecordingTakesItsPlace() {
        assertTrue(DownloadUpgrade.sameRecording(song(), song(title = "Yellow (Remastered 2011)", seconds = 268)))
        assertFalse("live", DownloadUpgrade.sameRecording(song(), song(title = "Yellow (Live)")))
        assertFalse("cover", DownloadUpgrade.sameRecording(song(), song(artist = "Dean Lewis")))
        assertFalse("another length", DownloadUpgrade.sameRecording(song(), song(seconds = 290)))
    }
}
