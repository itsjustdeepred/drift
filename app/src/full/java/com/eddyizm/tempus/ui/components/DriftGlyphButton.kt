package com.eddyizm.tempus.ui.components

import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.material3.minimumInteractiveComponentSize
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.eddyizm.tempus.R

/**
 * Drift: a text glyph ("←", "⋮", "✕") used as a button. Same look as the bare glyph, but with a 48 dp
 * touch target, the button role and a spoken [label] instead of the glyph itself.
 */
@Composable
fun DriftGlyphButton(
    glyph: String,
    label: String,
    color: Color,
    fontSize: TextUnit,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    Box(
        modifier.minimumInteractiveComponentSize().clip(CircleShape)
            .clickable(onClick = onClick)
            .semantics { role = Role.Button; contentDescription = label }
            .defaultMinSize(minWidth = 48.dp, minHeight = 48.dp),
        contentAlignment = Alignment.Center,
    ) { Text(glyph, color = color, fontSize = fontSize, modifier = Modifier.clearAndSetSemantics { }) }
}

/** Drift: short error text shown in place of a list that failed to load, with an optional "Retry". */
@Composable
fun DriftErrorNote(text: String, modifier: Modifier = Modifier, onRetry: (() -> Unit)? = null) {
    Column(modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp)) {
        Text(text, color = DriftPalette.textLo, fontSize = 14.sp)
        if (onRetry != null) {
            val accent = com.eddyizm.tempus.helper.DriftAccent.composeText
            Box(
                Modifier.padding(top = 4.dp).minimumInteractiveComponentSize().clip(RoundedCornerShape(50))
                    .border(1.dp, accent, RoundedCornerShape(50))
                    .clickable(role = Role.Button, onClick = onRetry)
                    .padding(horizontal = 16.dp, vertical = 8.dp),
            ) { Text(stringResource(R.string.lite_retry), color = accent, fontSize = 13.sp, fontWeight = FontWeight.Bold) }
        }
    }
}

/** Drift: localized label for a Deezer record type ("album", "single", "ep", "compile"); null when unknown. */
@Composable
fun driftRecordTypeLabel(type: String?): String? = when (type?.trim()?.lowercase()) {
    null, "" -> null
    "album" -> stringResource(R.string.lite_album)
    "single" -> stringResource(R.string.fixf_type_single)
    "ep" -> stringResource(R.string.fixf_type_ep)
    "compile", "compilation" -> stringResource(R.string.fixf_type_compilation)
    else -> type?.replaceFirstChar { it.uppercase() }
}
