using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

[InitializeOnLoad]
public static class AutoPlayOnLaunch
{
    static AutoPlayOnLaunch()
    {
        if (!HasArg("--mvs-autoplay")) return;
        EditorApplication.delayCall += StartPlayMode;
    }

    static void StartPlayMode()
    {
        Debug.Log("MVS_AUTOPLAY_REQUESTED");
        MetroidvaniaProductBuilder.OpenPlayableScene();
        EditorApplication.delayCall += FocusGameView;
    }

    static void FocusGameView()
    {
        var gameViewType = typeof(Editor).Assembly.GetType("UnityEditor.GameView");
        if (gameViewType == null) return;
        var window = EditorWindow.GetWindow(gameViewType);
        window.Focus();
        window.maximized = true;
        Debug.Log("MVS_AUTOPLAY_GAMEVIEW_FOCUSED_MAXIMIZED");
    }

    static bool HasArg(string arg)
    {
        foreach (var candidate in System.Environment.GetCommandLineArgs())
        {
            if (candidate == arg) return true;
        }

        return false;
    }
}
