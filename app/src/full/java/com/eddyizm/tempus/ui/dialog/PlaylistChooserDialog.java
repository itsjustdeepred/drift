package com.eddyizm.tempus.ui.dialog;

import android.graphics.Color;
import android.graphics.drawable.ColorDrawable;
import android.os.Bundle;
import android.view.Gravity;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowManager;
import android.widget.Toast;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.compose.ui.platform.ComposeView;
import androidx.fragment.app.DialogFragment;
import androidx.lifecycle.ViewModelProvider;

import com.eddyizm.tempus.R;
import com.eddyizm.tempus.subsonic.models.Playlist;
import com.eddyizm.tempus.util.Constants;
import com.eddyizm.tempus.viewmodel.PlaylistChooserViewModel;

/** Drift: "Add to a playlist", a panel from the bottom. What it shows is in PlaylistPickerList.kt. */
public class PlaylistChooserDialog extends DialogFragment {
    private PlaylistChooserViewModel playlistChooserViewModel;

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater inflater, @Nullable ViewGroup container, @Nullable Bundle savedInstanceState) {
        playlistChooserViewModel = new ViewModelProvider(requireActivity()).get(PlaylistChooserViewModel.class);
        playlistChooserViewModel.forgetVisibility();
        setSongInfo();

        ComposeView view = new ComposeView(requireContext());
        PlaylistPickerList.attach(view, playlistChooserViewModel.getPlaylistList(), this::addTo, this::launchPlaylistEditor,
                playlistChooserViewModel::setIsPlaylistPublic);
        return view;
    }

    @Override
    public void onStart() {
        super.onStart();

        Window window = requireDialog().getWindow();
        if (window == null) return;
        window.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
        window.setGravity(Gravity.BOTTOM);
        window.setLayout(ViewGroup.LayoutParams.MATCH_PARENT, (int) (getResources().getDisplayMetrics().heightPixels * 0.88f));
        window.setWindowAnimations(android.R.style.Animation_InputMethod);
        window.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
    }

    private void setSongInfo() {
        playlistChooserViewModel.setSongsToAdd(requireArguments().getParcelableArrayList(Constants.TRACKS_OBJECT));
    }

    private void launchPlaylistEditor() {
        Bundle bundle = new Bundle();
        bundle.putParcelableArrayList(
                Constants.TRACKS_OBJECT,
                playlistChooserViewModel.getSongsToAdd()
        );

        PlaylistEditorDialog editorDialog = new PlaylistEditorDialog(null);
        editorDialog.setArguments(bundle);
        editorDialog.show(
                requireActivity().getSupportFragmentManager(),
                null);

        dismiss();
    }

    private void addTo(Playlist playlist) {
        if (playlistChooserViewModel.getSongsToAdd() != null && !playlistChooserViewModel.getSongsToAdd().isEmpty()) {
            playlistChooserViewModel.addSongsToPlaylist(this, getDialog(), playlist.getId());
        } else {
            Toast.makeText(requireContext(), R.string.playlist_chooser_dialog_toast_add_failure, Toast.LENGTH_SHORT).show();
        }
    }
}
