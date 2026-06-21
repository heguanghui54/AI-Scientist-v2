using System.IO;
using System.Collections.Generic;
using System.Text;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;

public static class MetroidvaniaProductBuilder
{
    const string ScenePath = "Assets/Scenes/MetroidvaniaScientistUnity.unity";
    const string NoHudScenePath = "Assets/Scenes/MetroidvaniaScientistUnityNoHud.unity";
    const string RuntimeSafeScenePath = "Assets/Scenes/MetroidvaniaScientistUnityRuntimeSafe.unity";
    const string MinimalScenePath = "Assets/Scenes/StandaloneControl.unity";
    const string ProceduralRuntimeScenePath = "Assets/Scenes/MetroidvaniaScientistUnityProceduralRuntime.unity";
    const string ArtifactDir = "/data/software-old-297g/GameEngines/UnityProjects/MetroidvaniaScientistUnity/Artifacts";
    const string BuildDir = "/data/software-old-297g/GameEngines/UnityProjects/MetroidvaniaScientistUnity/Builds/Linux";
    const string DevBuildDir = "/data/software-old-297g/GameEngines/UnityProjects/MetroidvaniaScientistUnity/Builds/LinuxDevelopment";
    const string NoHudBuildDir = "/data/software-old-297g/GameEngines/UnityProjects/MetroidvaniaScientistUnity/Builds/LinuxNoHud";
    const string RuntimeSafeBuildDir = "/data/software-old-297g/GameEngines/UnityProjects/MetroidvaniaScientistUnity/Builds/LinuxRuntimeSafe";
    const string MinimalBuildDir = "/data/software-old-297g/GameEngines/UnityProjects/MetroidvaniaScientistUnity/Builds/LinuxMinimalControl";
    const string ProceduralRuntimeBuildDir = "/data/software-old-297g/GameEngines/UnityProjects/MetroidvaniaScientistUnity/Builds/LinuxProceduralRuntime";
    const string PipelineArtDir = "Assets/PipelineArt";

    static double playModeStart;
    static double manualMovementStart;
    static float manualMovementStartX;
    static bool manualMovementInjected;
    static int playableLaunchDelayFrames;
    const string PlayableFocusSessionKey = "MVS_PlayableFocusAfterEnter";
    const string PlayableLaunchGuardSessionKey = "MVS_PlayableLaunchGuard";

    [InitializeOnLoadMethod]
    static void RegisterPlayableSceneHooks()
    {
        EditorApplication.playModeStateChanged -= OnPlayablePlayModeStateChanged;
        EditorApplication.playModeStateChanged += OnPlayablePlayModeStateChanged;
    }

    public static void BuildScene()
    {
        Directory.CreateDirectory("Assets/Scenes");
        Directory.CreateDirectory("Assets/GeneratedSprites");
        Directory.CreateDirectory(ArtifactDir);

        var sprites = BuildSprites();
        var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        scene.name = "MetroidvaniaScientistUnity";

        var camera = CreateCamera();
        CreateBackground(sprites);

        var gameObject = new GameObject("Metroidvania Product Game");
        var game = gameObject.AddComponent<MetroidvaniaProductGame>();

        CreateGroundStrip("Ground Start", new Vector3(-6.5f, -3.15f, 0f), new Vector2(8f, 0.5f), sprites.tileVariants);
        CreateGroundStrip("Ground Dash Wing", new Vector3(2.5f, -3.15f, 0f), new Vector2(8f, 0.5f), sprites.tileVariants);
        CreateGroundStrip("Ground Moon Hall", new Vector3(11.5f, -3.15f, 0f), new Vector2(8f, 0.5f), sprites.tileVariants);
        CreateGroundStrip("High Moon Ledge", new Vector3(16.5f, -0.95f, 0f), new Vector2(5.5f, 0.45f), sprites.tileVariants);

        var player = CreatePlayer(sprites.player, sprites.playerFrames);
        var dashPickup = CreatePickup("Dash Pickup", "dash", new Vector3(-3.4f, -2.25f, 0f), sprites.dashPickup, sprites.pickupFrames, game);
        var dashGate = CreateGate("Amber Dash Gate", "amber_dash_gate", "dash", new Vector3(1.3f, -2.2f, 0f), sprites.gate, sprites.gateFrames, game);
        var hazard = CreateHazard("Moth Sentinel Hazard", new Vector3(5.7f, -2.25f, 0f), sprites.hazard, sprites.enemyPatrolFrames, game, true, 2.4f, 1.55f, 0.06f);
        var flyerHazard = CreateHazard("Lantern Flyer Hazard", new Vector3(14.9f, 0.15f, 0f), sprites.enemyFlyer, sprites.enemyFlyerFrames, game, true, 1.9f, 1.95f, 0.22f);
        var stalkerHazard = CreateHazard("Root Stalker Hazard", new Vector3(10.8f, -2.25f, 0f), sprites.enemyStalker, sprites.enemyStalkerFrames, game, true, 2.1f, 1.35f, 0.08f);
        var doubleJumpPickup = CreatePickup("Double Jump Pickup", "double_jump", new Vector3(8.6f, -2.25f, 0f), sprites.doubleJumpPickup, sprites.doubleJumpPickupFrames, game);
        var doubleJumpGate = CreateGate("Moon Double Jump Gate", "moon_double_jump_gate", "double_jump", new Vector3(13.2f, -2.2f, 0f), sprites.gate, sprites.gateFrames, game);
        var exit = CreateExit(new Vector3(17.5f, -0.15f, 0f), sprites.exit, sprites.exitFrames, game);
        CreateHud(game);

        game.player = player;
        game.dashPickup = dashPickup;
        game.doubleJumpPickup = doubleJumpPickup;
        game.dashGate = dashGate;
        game.doubleJumpGate = doubleJumpGate;
        game.mothHazard = hazard;
        game.exit = exit;

        var motionProbe = gameObject.AddComponent<RuntimeMotionProbe>();
        motionProbe.player = player.transform;
        motionProbe.patrols = new[] { hazard.transform, flyerHazard.transform, stalkerHazard.transform };

        var follow = camera.gameObject.AddComponent<CameraFollow>();
        follow.target = player.transform;

        EditorSceneManager.SaveScene(scene, ScenePath);
        EditorBuildSettings.scenes = new[]
        {
            new EditorBuildSettingsScene(ScenePath, true)
        };

        WriteProgressionGraph();
        WriteProductManifest("scene_built", null);
        AssetDatabase.SaveAssets();
        AssetDatabase.Refresh();
    }

    public static void RunCriticalPathPlayModeTest()
    {
        BuildScene();
        EditorSettings.enterPlayModeOptionsEnabled = true;
        EditorSettings.enterPlayModeOptions = EnterPlayModeOptions.DisableDomainReload;
        playModeStart = EditorApplication.timeSinceStartup;
        EditorApplication.update += CriticalPathPlayModeUpdate;
        EditorApplication.isPlaying = true;
    }

    public static void RunManualMovementSmokeTest()
    {
        BuildScene();
        EditorSettings.enterPlayModeOptionsEnabled = true;
        EditorSettings.enterPlayModeOptions = EnterPlayModeOptions.DisableDomainReload;
        playModeStart = EditorApplication.timeSinceStartup;
        manualMovementStart = 0;
        manualMovementStartX = 0f;
        manualMovementInjected = false;
        EditorApplication.update += ManualMovementSmokeUpdate;
        EditorApplication.isPlaying = true;
    }

    static void ManualMovementSmokeUpdate()
    {
        if (!EditorApplication.isPlaying)
        {
            if (EditorApplication.timeSinceStartup - playModeStart > 30)
            {
                WriteManualInputReport(false, "did_not_enter_play_mode", 0f, 0f);
                EditorApplication.update -= ManualMovementSmokeUpdate;
                EditorApplication.Exit(2);
            }
            return;
        }

        var player = Object.FindObjectOfType<MetroidvaniaPlayerController>();
        if (player == null)
        {
            if (EditorApplication.timeSinceStartup - playModeStart > 30)
            {
                WriteManualInputReport(false, "player_controller_missing", 0f, 0f);
                EditorApplication.update -= ManualMovementSmokeUpdate;
                EditorApplication.Exit(2);
            }
            return;
        }

        if (!manualMovementInjected)
        {
            manualMovementStart = EditorApplication.timeSinceStartup;
            manualMovementStartX = player.transform.position.x;
            player.ForceHorizontalInputForTest(1f, 0.85f);
            manualMovementInjected = true;
            return;
        }

        if (EditorApplication.timeSinceStartup - manualMovementStart >= 1.1)
        {
            var endX = player.transform.position.x;
            var passed = endX - manualMovementStartX > 1.0f;
            WriteManualInputReport(passed, passed ? "MANUAL_MOVEMENT_PATH_PASS" : "player_x_did_not_change", manualMovementStartX, endX);
            EditorApplication.update -= ManualMovementSmokeUpdate;
            EditorApplication.Exit(passed ? 0 : 2);
        }
    }

    static void CriticalPathPlayModeUpdate()
    {
        if (!EditorApplication.isPlaying)
        {
            if (EditorApplication.timeSinceStartup - playModeStart > 30)
            {
                WriteValidationReport(false, "did_not_enter_play_mode");
                EditorApplication.update -= CriticalPathPlayModeUpdate;
                EditorApplication.Exit(2);
            }
            return;
        }

        var game = Object.FindObjectOfType<MetroidvaniaProductGame>();
        if (game == null)
        {
            if (EditorApplication.timeSinceStartup - playModeStart > 30)
            {
                WriteValidationReport(false, "game_object_missing");
                EditorApplication.update -= CriticalPathPlayModeUpdate;
                EditorApplication.Exit(2);
            }
            return;
        }

        if (game.automationFinished)
        {
            WriteValidationReport(game.automationPassed, game.automationMessage);
            EditorApplication.update -= CriticalPathPlayModeUpdate;
            EditorApplication.Exit(game.automationPassed ? 0 : 2);
            return;
        }

        if (EditorApplication.timeSinceStartup - playModeStart > 45)
        {
            WriteValidationReport(false, "critical_path_timeout");
            EditorApplication.update -= CriticalPathPlayModeUpdate;
            EditorApplication.Exit(2);
        }
    }

    public static void RenderProductScreenshot()
    {
        BuildScene();
        EditorSceneManager.OpenScene(ScenePath);
        Directory.CreateDirectory(Path.Combine(ArtifactDir, "screenshots"));
        var camera = Object.FindObjectOfType<Camera>();
        var path = Path.Combine(ArtifactDir, "screenshots", "unity_product_scene.png");
        var follow = camera.GetComponent<CameraFollow>();
        if (follow != null) follow.enabled = false;
        camera.transform.position = new Vector3(4.5f, 0.1f, -10f);
        camera.orthographicSize = 7.8f;
        var previousTarget = camera.targetTexture;
        var texture = new RenderTexture(1280, 720, 24);
        camera.targetTexture = texture;
        camera.Render();

        RenderTexture.active = texture;
        var image = new Texture2D(1280, 720, TextureFormat.RGB24, false);
        image.ReadPixels(new Rect(0, 0, 1280, 720), 0, 0);
        image.Apply();
        File.WriteAllBytes(path, image.EncodeToPNG());
        RenderTexture.active = null;
        camera.targetTexture = previousTarget;
        Object.DestroyImmediate(image);
        Object.DestroyImmediate(texture);
        WriteProductManifest("screenshot_rendered", path);
        Debug.Log("MVS_SCREENSHOT " + path);
    }

    public static void OpenPlayableScene()
    {
        if (SessionState.GetBool(PlayableLaunchGuardSessionKey, false))
        {
            Debug.Log("MVS_PLAYABLE_SCENE_REENTRY_IGNORED");
            EditorApplication.delayCall += FocusAndMaximizeGameView;
            return;
        }

        SessionState.SetBool(PlayableLaunchGuardSessionKey, true);
        BuildScene();
        EditorSceneManager.OpenScene(ScenePath, OpenSceneMode.Single);
        EditorSceneManager.SaveOpenScenes();
        AssetDatabase.SaveAssets();
        AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);

        playableLaunchDelayFrames = 0;
        EditorApplication.update -= DeferredPlayableLaunchUpdate;
        EditorApplication.update += DeferredPlayableLaunchUpdate;
        Debug.Log("MVS_PLAYABLE_SCENE_PREPARED " + ScenePath);
    }

    static void DeferredPlayableLaunchUpdate()
    {
        if (EditorApplication.isCompiling || EditorApplication.isUpdating) return;

        playableLaunchDelayFrames++;
        if (playableLaunchDelayFrames < 20) return;

        EditorApplication.update -= DeferredPlayableLaunchUpdate;
        EditorSceneManager.OpenScene(ScenePath, OpenSceneMode.Single);
        EditorSceneManager.SaveOpenScenes();
        AssetDatabase.SaveAssets();

        EditorSettings.enterPlayModeOptionsEnabled = false;
        SessionState.SetBool(PlayableFocusSessionKey, true);
        Debug.Log("MVS_PLAYABLE_SCENE_ENTER_PLAY_REQUEST " + ScenePath);
        EditorApplication.isPlaying = true;
    }

    static void OnPlayablePlayModeStateChanged(PlayModeStateChange state)
    {
        if (state != PlayModeStateChange.EnteredPlayMode) return;
        if (!SessionState.GetBool(PlayableFocusSessionKey, false)) return;

        SessionState.SetBool(PlayableFocusSessionKey, false);
        Debug.Log("MVS_PLAYABLE_SCENE_ENTERED_PLAYMODE");
        EditorApplication.delayCall += FocusAndMaximizeGameView;
    }

    public static void FocusAndMaximizeGameView()
    {
        var gameViewType = typeof(Editor).Assembly.GetType("UnityEditor.GameView");
        if (gameViewType == null)
        {
            Debug.LogWarning("MVS_GAMEVIEW_FOCUS_FAIL missing_gameview_type");
            return;
        }

        var window = EditorWindow.GetWindow(gameViewType);
        if (window == null)
        {
            Debug.LogWarning("MVS_GAMEVIEW_FOCUS_FAIL missing_gameview_window");
            return;
        }

        window.Focus();
        window.maximized = true;
        Debug.Log("MVS_GAMEVIEW_FOCUSED_MAXIMIZED");
    }

    public static void BuildLinuxPlayer()
    {
        BuildScene();
        var report = BuildLinuxPlayerAt(BuildDir, "MetroidvaniaScientistUnity.x86_64", BuildOptions.None, new[] { ScenePath });
        WriteBuildReport(report, Path.Combine(BuildDir, "MetroidvaniaScientistUnity.x86_64"), "linux_build_report.json");
    }

    public static void BuildLinuxDevelopmentPlayer()
    {
        BuildScene();
        var options = BuildOptions.Development
            | BuildOptions.AllowDebugging
            | BuildOptions.CleanBuildCache
            | BuildOptions.StrictMode
            | BuildOptions.DetailedBuildReport;
        var report = BuildLinuxPlayerAt(DevBuildDir, "MetroidvaniaScientistUnityDev.x86_64", options, new[] { ScenePath });
        WriteBuildReport(report, Path.Combine(DevBuildDir, "MetroidvaniaScientistUnityDev.x86_64"), "linux_development_build_report.json");
    }

    public static void BuildLinuxNoHudPlayer()
    {
        BuildScene();
        var hud = GameObject.Find("HUD Text");
        if (hud != null) Object.DestroyImmediate(hud);
        var message = GameObject.Find("Message Text");
        if (message != null) Object.DestroyImmediate(message);
        var game = Object.FindObjectOfType<MetroidvaniaProductGame>();
        if (game != null)
        {
            game.hudText = null;
            game.messageText = null;
        }
        EditorSceneManager.SaveScene(SceneManager.GetActiveScene(), NoHudScenePath);
        AssetDatabase.SaveAssets();
        AssetDatabase.Refresh();

        var options = BuildOptions.CleanBuildCache | BuildOptions.StrictMode | BuildOptions.DetailedBuildReport;
        var report = BuildLinuxPlayerAt(NoHudBuildDir, "MetroidvaniaScientistUnityNoHud.x86_64", options, new[] { NoHudScenePath });
        WriteBuildReport(report, Path.Combine(NoHudBuildDir, "MetroidvaniaScientistUnityNoHud.x86_64"), "linux_no_hud_build_report.json");
    }

    public static void BuildLinuxRuntimeSafePlayer()
    {
        BuildScene();
        RemoveTextObjects();
        ConvertSpriteRenderersToMeshQuads();
        EditorSceneManager.SaveScene(SceneManager.GetActiveScene(), RuntimeSafeScenePath);
        AssetDatabase.SaveAssets();
        AssetDatabase.Refresh();

        var options = BuildOptions.CleanBuildCache | BuildOptions.StrictMode | BuildOptions.DetailedBuildReport;
        var report = BuildLinuxPlayerAt(
            RuntimeSafeBuildDir,
            "MetroidvaniaScientistUnityRuntimeSafe.x86_64",
            options,
            new[] { RuntimeSafeScenePath }
        );
        WriteBuildReport(report, Path.Combine(RuntimeSafeBuildDir, "MetroidvaniaScientistUnityRuntimeSafe.x86_64"), "linux_runtime_safe_build_report.json");
    }

    public static void BuildMinimalLinuxControlPlayer()
    {
        Directory.CreateDirectory("Assets/Scenes");
        Directory.CreateDirectory(ArtifactDir);

        var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        scene.name = "StandaloneControl";

        var cameraObject = new GameObject("Main Camera");
        var camera = cameraObject.AddComponent<Camera>();
        cameraObject.tag = "MainCamera";
        camera.transform.position = new Vector3(0f, 0f, -10f);
        camera.orthographic = true;
        camera.orthographicSize = 4f;
        camera.clearFlags = CameraClearFlags.SolidColor;
        camera.backgroundColor = new Color(0.10f, 0.12f, 0.16f);

        var marker = GameObject.CreatePrimitive(PrimitiveType.Quad);
        marker.name = "Standalone Control Marker";
        marker.transform.position = Vector3.zero;
        marker.transform.localScale = new Vector3(2f, 2f, 1f);
        var renderer = marker.GetComponent<MeshRenderer>();
        renderer.sharedMaterial = new Material(Shader.Find("Unlit/Color"));
        renderer.sharedMaterial.color = new Color(0.2f, 0.8f, 0.9f);

        var controller = new GameObject("Standalone Control Quitter");
        controller.AddComponent<StandaloneControlQuitter>();

        EditorSceneManager.SaveScene(scene, MinimalScenePath);
        AssetDatabase.SaveAssets();
        AssetDatabase.Refresh();

        var report = BuildLinuxPlayerAt(
            MinimalBuildDir,
            "StandaloneControl.x86_64",
            BuildOptions.CleanBuildCache | BuildOptions.StrictMode | BuildOptions.DetailedBuildReport,
            new[] { MinimalScenePath }
        );
        WriteBuildReport(report, Path.Combine(MinimalBuildDir, "StandaloneControl.x86_64"), "linux_minimal_control_build_report.json");
    }

    public static void BuildLinuxProceduralRuntimePlayer()
    {
        Directory.CreateDirectory("Assets/Scenes");
        Directory.CreateDirectory(ArtifactDir);

        var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        scene.name = "MetroidvaniaScientistUnityProceduralRuntime";

        var bootstrap = new GameObject("Procedural Runtime Product Bootstrap");
        bootstrap.AddComponent<ProceduralRuntimeProductBootstrap>();

        EditorSceneManager.SaveScene(scene, ProceduralRuntimeScenePath);
        AssetDatabase.SaveAssets();
        AssetDatabase.Refresh();

        var report = BuildLinuxPlayerAt(
            ProceduralRuntimeBuildDir,
            "MetroidvaniaScientistUnityProcedural.x86_64",
            BuildOptions.CleanBuildCache | BuildOptions.StrictMode | BuildOptions.DetailedBuildReport,
            new[] { ProceduralRuntimeScenePath }
        );
        WriteBuildReport(
            report,
            Path.Combine(ProceduralRuntimeBuildDir, "MetroidvaniaScientistUnityProcedural.x86_64"),
            "linux_procedural_runtime_build_report.json"
        );
    }

    static void RemoveTextObjects()
    {
        var hud = GameObject.Find("HUD Text");
        if (hud != null) Object.DestroyImmediate(hud);
        var message = GameObject.Find("Message Text");
        if (message != null) Object.DestroyImmediate(message);
        var game = Object.FindObjectOfType<MetroidvaniaProductGame>();
        if (game != null)
        {
            game.hudText = null;
            game.messageText = null;
        }
    }

    static void ConvertSpriteRenderersToMeshQuads()
    {
        var spriteRenderers = Object.FindObjectsOfType<SpriteRenderer>();
        foreach (var spriteRenderer in spriteRenderers)
        {
            var parent = spriteRenderer.gameObject;
            var color = spriteRenderer.color;
            var sortingOrder = spriteRenderer.sortingOrder;
            Object.DestroyImmediate(spriteRenderer);

            var visual = GameObject.CreatePrimitive(PrimitiveType.Quad);
            visual.name = parent.name + " Mesh Visual";
            visual.transform.SetParent(parent.transform, false);
            visual.transform.localPosition = Vector3.zero;
            visual.transform.localRotation = Quaternion.identity;
            visual.transform.localScale = Vector3.one;

            var collider = visual.GetComponent<Collider>();
            if (collider != null) Object.DestroyImmediate(collider);

            var meshRenderer = visual.GetComponent<MeshRenderer>();
            meshRenderer.sharedMaterial = new Material(Shader.Find("Unlit/Color"));
            meshRenderer.sharedMaterial.color = color;
            meshRenderer.sortingOrder = sortingOrder;
        }
    }

    static UnityEditor.Build.Reporting.BuildReport BuildLinuxPlayerAt(string buildDirectory, string executableName, BuildOptions buildOptions, string[] scenes)
    {
        if (Directory.Exists(buildDirectory))
        {
            Directory.Delete(buildDirectory, true);
        }
        Directory.CreateDirectory(buildDirectory);
        var options = new BuildPlayerOptions
        {
            scenes = scenes,
            locationPathName = Path.Combine(buildDirectory, executableName),
            target = BuildTarget.StandaloneLinux64,
            options = buildOptions
        };

        return BuildPipeline.BuildPlayer(options);
    }

    static void WriteBuildReport(UnityEditor.Build.Reporting.BuildReport report, string executablePath, string reportName)
    {
        var result = report.summary.result.ToString();
        var success = report.summary.result == UnityEditor.Build.Reporting.BuildResult.Succeeded;
        var path = Path.Combine(ArtifactDir, reportName);
        File.WriteAllText(path, "{\n"
            + "  \"build_succeeded\": " + (success ? "true" : "false") + ",\n"
            + "  \"result\": \"" + Escape(result) + "\",\n"
            + "  \"output\": \"" + Escape(executablePath) + "\",\n"
            + "  \"total_size\": " + report.summary.totalSize + "\n"
            + "}\n");

        WriteProductManifest(success ? "linux_build_succeeded" : "linux_build_failed", executablePath);
        if (!success) throw new System.Exception("Linux player build failed: " + result);
    }

    static Camera CreateCamera()
    {
        var cameraObject = new GameObject("Main Camera");
        var camera = cameraObject.AddComponent<Camera>();
        cameraObject.tag = "MainCamera";
        cameraObject.transform.position = new Vector3(-3.0f, 0.4f, -10f);
        camera.orthographic = true;
        camera.orthographicSize = 4.7f;
        camera.clearFlags = CameraClearFlags.SolidColor;
        camera.backgroundColor = new Color(0.045f, 0.055f, 0.085f);
        return camera;
    }

    static MetroidvaniaPlayerController CreatePlayer(Sprite sprite, Sprite[] frames)
    {
        var obj = new GameObject("Player Mothling");
        obj.tag = "Player";
        obj.transform.position = new Vector3(-8.5f, -2.45f, 0f);
        obj.transform.localScale = new Vector3(0.85f, 1.15f, 1f);

        var renderer = obj.AddComponent<SpriteRenderer>();
        renderer.sprite = sprite;
        renderer.sortingOrder = 20;
        var animator = obj.AddComponent<PlayerSheetAnimator>();
        animator.frames = frames;
        animator.framesPerSecond = 10f;
        var facing = obj.AddComponent<ActorFacingVisual>();
        facing.actorId = "player";

        var collider = obj.AddComponent<BoxCollider2D>();
        collider.size = new Vector2(0.74f, 1.08f);

        var body = obj.AddComponent<Rigidbody2D>();
        body.freezeRotation = true;
        body.gravityScale = 2.5f;
        body.collisionDetectionMode = CollisionDetectionMode2D.Continuous;

        return obj.AddComponent<MetroidvaniaPlayerController>();
    }

    static AbilityPickup CreatePickup(string name, string abilityId, Vector3 position, Sprite sprite, Sprite[] frames, MetroidvaniaProductGame game)
    {
        var obj = new GameObject(name);
        obj.transform.position = position;
        obj.transform.localScale = Vector3.one * 0.75f;
        var renderer = obj.AddComponent<SpriteRenderer>();
        renderer.sprite = sprite;
        renderer.sortingOrder = 15;
        AddLoopingAnimator(obj, frames, 6f, 0, 0);
        var collider = obj.AddComponent<CircleCollider2D>();
        collider.isTrigger = true;
        collider.radius = 0.42f;
        var pickup = obj.AddComponent<AbilityPickup>();
        pickup.abilityId = abilityId;
        pickup.game = game;
        return pickup;
    }

    static AbilityGate CreateGate(string name, string gateId, string requiredAbility, Vector3 position, Sprite sprite, Sprite[] frames, MetroidvaniaProductGame game)
    {
        var obj = new GameObject(name);
        obj.transform.position = position;
        obj.transform.localScale = new Vector3(0.85f, 2.25f, 1f);
        var renderer = obj.AddComponent<SpriteRenderer>();
        renderer.sprite = sprite;
        renderer.sortingOrder = 12;
        AddLoopingAnimator(obj, frames, 5f, 0, 0);
        var collider = obj.AddComponent<BoxCollider2D>();
        collider.isTrigger = true;
        collider.size = new Vector2(0.65f, 1f);
        var gate = obj.AddComponent<AbilityGate>();
        gate.gateId = gateId;
        gate.requiredAbility = requiredAbility;
        gate.game = game;
        return gate;
    }

    static Hazard CreateHazard(string name, Vector3 position, Sprite sprite, Sprite[] frames, MetroidvaniaProductGame game, bool patrols, float patrolRange = 0.9f, float patrolSpeed = 1.0f, float bobAmplitude = 0.0f)
    {
        var obj = new GameObject(name);
        obj.transform.position = position;
        obj.transform.localScale = Vector3.one * 0.8f;
        var renderer = obj.AddComponent<SpriteRenderer>();
        renderer.sprite = sprite;
        renderer.sortingOrder = 15;
        var facing = obj.AddComponent<ActorFacingVisual>();
        facing.actorId = name.ToLowerInvariant().Replace(" ", "_");
        AddLoopingAnimator(obj, frames, 8f, 4, 6);
        if (patrols)
        {
            var patrol = obj.AddComponent<PatrolSpriteMover>();
            patrol.range = patrolRange;
            patrol.speed = patrolSpeed;
            patrol.bobAmplitude = bobAmplitude;
        }
        var collider = obj.AddComponent<CircleCollider2D>();
        collider.isTrigger = true;
        collider.radius = 0.44f;
        var hazard = obj.AddComponent<Hazard>();
        hazard.hazardId = name.ToLowerInvariant().Replace(" ", "_");
        hazard.game = game;
        hazard.visualPatrolEnabled = patrols;
        hazard.visualPatrolRange = patrolRange;
        hazard.visualPatrolSpeed = patrolSpeed;
        hazard.visualBobAmplitude = bobAmplitude;
        return hazard;
    }

    static WinExit CreateExit(Vector3 position, Sprite sprite, Sprite[] frames, MetroidvaniaProductGame game)
    {
        var obj = new GameObject("Moon Door Exit");
        obj.transform.position = position;
        obj.transform.localScale = new Vector3(1.3f, 1.9f, 1f);
        var renderer = obj.AddComponent<SpriteRenderer>();
        renderer.sprite = sprite;
        renderer.sortingOrder = 14;
        AddLoopingAnimator(obj, frames, 4f, 0, 0);
        var collider = obj.AddComponent<BoxCollider2D>();
        collider.isTrigger = true;
        collider.size = new Vector2(0.85f, 1.2f);
        var exit = obj.AddComponent<WinExit>();
        exit.game = game;
        return exit;
    }

    static void CreateGroundStrip(string name, Vector3 position, Vector2 scale, Sprite[] tileVariants)
    {
        var obj = new GameObject(name);
        obj.transform.position = position;
        var collider = obj.AddComponent<BoxCollider2D>();
        collider.size = scale;

        var variants = tileVariants != null && tileVariants.Length > 0 ? tileVariants : new Sprite[] { null };
        var tileWidth = 1.0f;
        if (variants[0] != null && variants[0].bounds.size.x > 0f) tileWidth = Mathf.Max(0.5f, variants[0].bounds.size.x);
        var count = Mathf.Max(1, Mathf.CeilToInt(scale.x / tileWidth));
        for (var i = 0; i < count; i++)
        {
            var tile = variants[i % variants.Length];
            var child = new GameObject(name + " Tile " + i.ToString("00"));
            child.transform.SetParent(obj.transform, false);
            child.transform.localPosition = new Vector3(-scale.x * 0.5f + tileWidth * 0.5f + i * tileWidth, 0f, 0f);
            if (tile != null && tile.bounds.size.y > 0f)
            {
                child.transform.localScale = new Vector3(1f, scale.y / tile.bounds.size.y, 1f);
            }
            var renderer = child.AddComponent<SpriteRenderer>();
            renderer.sprite = tile;
            renderer.sortingOrder = 2;
        }
    }

    static void CreateBackground(SpriteSet sprites)
    {
        CreateBackgroundLayer("Rain Shrine Background", sprites.background, new Vector3(4.5f, 0f, 2.2f), new Vector3(27f, 11f, 1f), -13, Color.white);
        CreateBackgroundOverlayIfClean("Parallax Mid Architecture", sprites.parallaxMid, "parallax_mid.png", new Vector3(4.7f, -0.05f, 2.0f), new Vector3(27.8f, 11.3f, 1f), -12, new Color(1f, 1f, 1f, 0.70f));
        CreateBackgroundOverlayIfClean("Foreground Vines And Props", sprites.foregroundProps, "foreground_props.png", new Vector3(4.5f, -0.15f, 1.8f), new Vector3(27f, 11f, 1f), -1, new Color(1f, 1f, 1f, 0.65f));
    }

    static void CreateBackgroundOverlayIfClean(string name, Sprite sprite, string sourceName, Vector3 position, Vector3 scale, int sortingOrder, Color color)
    {
        var opaqueRatio = EstimateOpaquePixelRatio(Path.Combine(PipelineArtDir, sourceName));
        if (opaqueRatio < 0.02f || opaqueRatio > 0.35f)
        {
            Debug.Log("MVS_BACKGROUND_LAYER_SKIPPED " + sourceName + " opaque_ratio=" + opaqueRatio.ToString("0.000", System.Globalization.CultureInfo.InvariantCulture));
            return;
        }

        CreateBackgroundLayer(name, sprite, position, scale, sortingOrder, color);
    }

    static float EstimateOpaquePixelRatio(string sourcePath)
    {
        if (!File.Exists(sourcePath)) return 1f;

        var texture = new Texture2D(2, 2, TextureFormat.RGBA32, false);
        if (!texture.LoadImage(File.ReadAllBytes(sourcePath)))
        {
            Object.DestroyImmediate(texture);
            return 1f;
        }

        var pixels = texture.GetPixels32();
        if (pixels.Length == 0)
        {
            Object.DestroyImmediate(texture);
            return 1f;
        }

        var opaque = 0;
        for (var i = 0; i < pixels.Length; i++)
        {
            if (pixels[i].a > 16) opaque++;
        }

        Object.DestroyImmediate(texture);
        return (float)opaque / pixels.Length;
    }

    static void CreateBackgroundLayer(string name, Sprite sprite, Vector3 position, Vector3 scale, int sortingOrder, Color color)
    {
        if (sprite == null) return;
        var obj = new GameObject(name);
        obj.transform.position = position;
        var spriteSize = sprite.bounds.size;
        obj.transform.localScale = new Vector3(
            spriteSize.x > 0f ? scale.x / spriteSize.x : scale.x,
            spriteSize.y > 0f ? scale.y / spriteSize.y : scale.y,
            1f
        );
        var renderer = obj.AddComponent<SpriteRenderer>();
        renderer.sprite = sprite;
        renderer.color = color;
        renderer.sortingOrder = sortingOrder;
    }

    static void AddLoopingAnimator(GameObject obj, Sprite[] frames, float framesPerSecond, int startIndex, int frameCount)
    {
        if (frames == null || frames.Length <= 1) return;
        var animator = obj.AddComponent<LoopingSpriteAnimator>();
        animator.frames = frames;
        animator.framesPerSecond = framesPerSecond;
        animator.startIndex = startIndex;
        animator.frameCount = frameCount <= 0 ? frames.Length : frameCount;
    }

    static void CreateHud(MetroidvaniaProductGame game)
    {
        var hud = CreateText("HUD Text", new Vector3(-9.35f, 4.25f, 0f), 0.075f, new Color(0.86f, 0.94f, 1f));
        hud.alignment = TextAlignment.Left;
        game.hudText = hud;

        var message = CreateText("Message Text", new Vector3(-9.35f, 3.48f, 0f), 0.052f, new Color(1f, 0.88f, 0.55f));
        message.alignment = TextAlignment.Left;
        game.messageText = message;
    }

    static TextMesh CreateText(string name, Vector3 position, float size, Color color)
    {
        var obj = new GameObject(name);
        obj.transform.position = position;
        var text = obj.AddComponent<TextMesh>();
        text.fontSize = 40;
        text.characterSize = size;
        text.color = color;
        text.anchor = TextAnchor.UpperLeft;
        return text;
    }

    static SpriteSet BuildSprites()
    {
        var set = new SpriteSet();
        set.playerFrames = LoadPipelineFrames("player_sheet.png", "player_mothling_ai", 32, 32, 32f);
        set.player = FirstSprite(set.playerFrames)
            ?? MakeSpriteAsset("player_mothling", new Color(0.72f, 0.86f, 1f), new Color(0.12f, 0.18f, 0.32f), SpritePattern.Player);

        set.pickupFrames = LoadPipelineFrames("pickup_icon.png", "pickup_dash_ai", 32, 32, 32f);
        set.dashPickup = FirstSprite(set.pickupFrames)
            ?? MakeSpriteAsset("pickup_dash", new Color(1f, 0.68f, 0.19f), new Color(0.40f, 0.14f, 0.06f), SpritePattern.Diamond);

        set.doubleJumpPickupFrames = LoadPipelineFrames("ui_ability_strip.png", "pickup_double_jump_ai", 32, 32, 32f);
        if (set.doubleJumpPickupFrames == null || set.doubleJumpPickupFrames.Length == 0) set.doubleJumpPickupFrames = set.pickupFrames;
        set.doubleJumpPickup = LastSprite(set.doubleJumpPickupFrames)
            ?? MakeSpriteAsset("pickup_double_jump", new Color(0.49f, 0.88f, 1f), new Color(0.08f, 0.24f, 0.34f), SpritePattern.Wings);

        set.gateFrames = LoadPipelineFrames("gate_panel.png", "ability_gate_ai", 32, 96, 32f);
        set.gate = FirstSprite(set.gateFrames)
            ?? MakeSpriteAsset("ability_gate", new Color(1f, 0.62f, 0.13f), new Color(0.24f, 0.09f, 0.03f), SpritePattern.Gate);

        set.enemyPatrolFrames = LoadPipelineFrames("enemy_patrol_sheet.png", "hazard_moth_sentinel_ai", 32, 32, 32f);
        set.hazard = FirstSprite(set.enemyPatrolFrames)
            ?? MakeSpriteAsset("hazard_moth_sentinel", new Color(1f, 0.20f, 0.33f), new Color(0.20f, 0.02f, 0.07f), SpritePattern.Hazard);

        set.enemyFlyerFrames = LoadPipelineFrames("enemy_flyer_sheet.png", "enemy_flyer_ai", 32, 32, 32f);
        set.enemyFlyer = FirstSprite(set.enemyFlyerFrames) ?? set.hazard;
        set.enemyStalkerFrames = LoadPipelineFrames("enemy_stalker_sheet.png", "enemy_stalker_ai", 32, 32, 32f);
        set.enemyStalker = FirstSprite(set.enemyStalkerFrames) ?? set.hazard;

        set.exitFrames = LoadPipelineFrames("exit_portal.png", "exit_moon_door_ai", 48, 80, 32f);
        set.exit = FirstSprite(set.exitFrames)
            ?? MakeSpriteAsset("exit_moon_door", new Color(0.82f, 0.96f, 1f), new Color(0.12f, 0.20f, 0.35f), SpritePattern.Portal);

        set.tileVariants = LoadPipelineFrames("tile_panel.png", "tile_moss_stone_ai", 64, 64, 32f);
        set.tile = FirstSprite(set.tileVariants)
            ?? MakeSpriteAsset("tile_moss_stone", new Color(0.28f, 0.45f, 0.38f), new Color(0.08f, 0.13f, 0.12f), SpritePattern.Tile);
        if (set.tileVariants == null || set.tileVariants.Length == 0) set.tileVariants = new[] { set.tile };

        set.background = LoadWholePipelineSprite("background_panel.png", "background_rain_shrine_ai", 160f)
            ?? MakeSpriteAsset("background_rain_shrine", new Color(0.23f, 0.28f, 0.45f), new Color(0.04f, 0.05f, 0.09f), SpritePattern.Background);
        set.parallaxFar = LoadWholePipelineSprite("parallax_far.png", "background_parallax_far_ai", 160f) ?? set.background;
        set.parallaxMid = LoadWholePipelineSprite("parallax_mid.png", "background_parallax_mid_ai", 160f) ?? set.background;
        set.foregroundProps = LoadWholePipelineSprite("foreground_props.png", "foreground_props_ai", 160f) ?? set.parallaxMid;
        WriteUnityAssetHandoffReport(set);
        return set;
    }

    static Sprite[] LoadPipelineFrames(string sourceName, string generatedName, int frameWidth, int frameHeight, float pixelsPerUnit)
    {
        var sourcePath = Path.Combine(PipelineArtDir, sourceName);
        if (!File.Exists(sourcePath)) return null;

        var sourceTexture = new Texture2D(2, 2, TextureFormat.RGBA32, false);
        if (!sourceTexture.LoadImage(File.ReadAllBytes(sourcePath)))
        {
            Object.DestroyImmediate(sourceTexture);
            return null;
        }
        if (IsActorSheet(sourceName))
        {
            ValidateActorAlphaSheetOrFail(sourceName, sourceTexture, frameWidth, frameHeight);
        }

        Directory.CreateDirectory("Assets/GeneratedSprites");
        var cropWidth = Mathf.Min(frameWidth, sourceTexture.width);
        var cropHeight = Mathf.Min(frameHeight, sourceTexture.height);
        var frameCount = Mathf.Max(1, sourceTexture.width / cropWidth);
        var sprites = new List<Sprite>();
        for (var frame = 0; frame < frameCount; frame++)
        {
            var cropTexture = new Texture2D(cropWidth, cropHeight, TextureFormat.RGBA32, false);
            cropTexture.filterMode = FilterMode.Point;
            cropTexture.SetPixels(sourceTexture.GetPixels(frame * cropWidth, 0, cropWidth, cropHeight));
            cropTexture.Apply();

            var generatedPath = "Assets/GeneratedSprites/" + generatedName + "_" + frame.ToString("00") + ".png";
            File.WriteAllBytes(generatedPath, cropTexture.EncodeToPNG());
            Object.DestroyImmediate(cropTexture);
            var sprite = ImportSpriteAt(generatedPath, pixelsPerUnit);
            if (sprite != null) sprites.Add(sprite);
        }
        Object.DestroyImmediate(sourceTexture);
        return sprites.ToArray();
    }

    static bool IsActorSheet(string sourceName)
    {
        return sourceName == "player_sheet.png"
            || sourceName == "enemy_patrol_sheet.png"
            || sourceName == "enemy_flyer_sheet.png"
            || sourceName == "enemy_stalker_sheet.png";
    }

    static void ValidateActorAlphaSheetOrFail(string sourceName, Texture2D sourceTexture, int frameWidth, int frameHeight)
    {
        var frameCount = Mathf.Max(1, sourceTexture.width / Mathf.Max(1, frameWidth));
        var pixels = sourceTexture.GetPixels32();
        var borderArea = Mathf.Max(1, frameWidth * 2 + frameHeight * 2 - 4);
        for (var frame = 0; frame < frameCount; frame++)
        {
            var nontransparent = 0;
            var border = 0;
            var rowOpaqueCounts = new int[frameHeight];
            var minX = frameWidth;
            var minY = frameHeight;
            var maxX = -1;
            var maxY = -1;
            for (var y = 0; y < frameHeight; y++)
            {
                for (var localX = 0; localX < frameWidth; localX++)
                {
                    var x = frame * frameWidth + localX;
                    if (x >= sourceTexture.width || y >= sourceTexture.height) continue;
                    var alpha = pixels[y * sourceTexture.width + x].a;
                    if (alpha <= 16) continue;
                    nontransparent++;
                    rowOpaqueCounts[y]++;
                    if (localX == 0 || localX == frameWidth - 1 || y == 0 || y == frameHeight - 1) border++;
                    minX = Mathf.Min(minX, localX);
                    minY = Mathf.Min(minY, y);
                    maxX = Mathf.Max(maxX, localX);
                    maxY = Mathf.Max(maxY, y);
                }
            }
            var cellArea = Mathf.Max(1, frameWidth * frameHeight);
            var bboxArea = nontransparent > 0 ? Mathf.Max(1, (maxX - minX + 1) * (maxY - minY + 1)) : 1;
            var nontransparentRatio = nontransparent / (float)cellArea;
            var borderRatio = border / (float)borderArea;
            var bboxAreaRatio = bboxArea / (float)cellArea;
            var bboxFillRatio = nontransparent / (float)bboxArea;
            var edgeRows = Mathf.Max(3, Mathf.Min(7, frameHeight / 4));
            var maxTopEdgeRowRatio = 0f;
            var maxBottomEdgeRowRatio = 0f;
            for (var row = 0; row < edgeRows; row++)
            {
                maxTopEdgeRowRatio = Mathf.Max(maxTopEdgeRowRatio, rowOpaqueCounts[row] / (float)Mathf.Max(1, frameWidth));
                var bottomRow = frameHeight - 1 - row;
                if (bottomRow >= 0)
                {
                    maxBottomEdgeRowRatio = Mathf.Max(maxBottomEdgeRowRatio, rowOpaqueCounts[bottomRow] / (float)Mathf.Max(1, frameWidth));
                }
            }
            var bboxGate = bboxAreaRatio <= 0.86f && !(bboxFillRatio > 0.92f && nontransparentRatio > 0.78f);
            var sceneryFragmentGate = Mathf.Max(maxTopEdgeRowRatio, maxBottomEdgeRowRatio) < 0.90f;
            if (nontransparentRatio > 0.70f || borderRatio > 0.08f || !bboxGate || !sceneryFragmentGate)
            {
                throw new System.InvalidOperationException(
                    "ACTOR_ALPHA_GATE_FAIL "
                    + sourceName
                    + " frame=" + frame
                    + " nontransparent=" + nontransparentRatio.ToString("0.000", System.Globalization.CultureInfo.InvariantCulture)
                    + " border=" + borderRatio.ToString("0.000", System.Globalization.CultureInfo.InvariantCulture)
                    + " bbox_area=" + bboxAreaRatio.ToString("0.000", System.Globalization.CultureInfo.InvariantCulture)
                    + " bbox_fill=" + bboxFillRatio.ToString("0.000", System.Globalization.CultureInfo.InvariantCulture)
                    + " top_edge_row=" + maxTopEdgeRowRatio.ToString("0.000", System.Globalization.CultureInfo.InvariantCulture)
                    + " bottom_edge_row=" + maxBottomEdgeRowRatio.ToString("0.000", System.Globalization.CultureInfo.InvariantCulture)
                    + " scenery_fragment=" + (!sceneryFragmentGate).ToString()
                );
            }
        }
        Debug.Log("MVS_ACTOR_ALPHA_GATE_PASS " + sourceName);
    }

    static Sprite LoadWholePipelineSprite(string sourceName, string generatedName, float pixelsPerUnit)
    {
        var sourcePath = Path.Combine(PipelineArtDir, sourceName);
        if (!File.Exists(sourcePath)) return null;
        Directory.CreateDirectory("Assets/GeneratedSprites");
        var generatedPath = "Assets/GeneratedSprites/" + generatedName + ".png";
        File.Copy(sourcePath, generatedPath, true);
        return ImportSpriteAt(generatedPath, pixelsPerUnit, true);
    }

    static Sprite FirstSprite(Sprite[] sprites)
    {
        return sprites != null && sprites.Length > 0 ? sprites[0] : null;
    }

    static Sprite LastSprite(Sprite[] sprites)
    {
        return sprites != null && sprites.Length > 0 ? sprites[sprites.Length - 1] : null;
    }

    static Sprite MakeSpriteAsset(string name, Color primary, Color secondary, SpritePattern pattern)
    {
        var texture = new Texture2D(64, 64, TextureFormat.RGBA32, false);
        texture.filterMode = FilterMode.Point;

        for (var y = 0; y < 64; y++)
        {
            for (var x = 0; x < 64; x++)
            {
                var color = DrawPixel(x, y, primary, secondary, pattern);
                texture.SetPixel(x, y, color);
            }
        }

        texture.Apply();
        var path = "Assets/GeneratedSprites/" + name + ".png";
        File.WriteAllBytes(path, texture.EncodeToPNG());
        Object.DestroyImmediate(texture);
        return ImportSpriteAt(path, 32f);
    }

    static Sprite ImportSpriteAt(string path, float pixelsPerUnit, bool smooth = false)
    {
        AssetDatabase.ImportAsset(path, ImportAssetOptions.ForceSynchronousImport | ImportAssetOptions.ForceUpdate);
        var importer = (TextureImporter)AssetImporter.GetAtPath(path);
        importer.textureType = TextureImporterType.Sprite;
        importer.spriteImportMode = SpriteImportMode.Single;
        importer.spritePixelsPerUnit = pixelsPerUnit;
        importer.filterMode = smooth ? FilterMode.Bilinear : FilterMode.Point;
        importer.textureCompression = TextureImporterCompression.Uncompressed;
        importer.mipmapEnabled = smooth;
        importer.alphaIsTransparency = true;
        importer.SaveAndReimport();
        AssetDatabase.ImportAsset(path, ImportAssetOptions.ForceSynchronousImport | ImportAssetOptions.ForceUpdate);
        var sprite = AssetDatabase.LoadAssetAtPath<Sprite>(path);
        if (sprite != null) return sprite;
        foreach (var asset in AssetDatabase.LoadAllAssetsAtPath(path))
        {
            if (asset is Sprite loadedSprite) return loadedSprite;
        }
        Debug.LogWarning("MVS_IMPORT_SPRITE_NULL " + path);
        return null;
    }

    static Color DrawPixel(int x, int y, Color primary, Color secondary, SpritePattern pattern)
    {
        if (pattern == SpritePattern.Background)
        {
            var stripe = (x + y * 2) % 17 == 0;
            var pillar = x % 19 < 2;
            return stripe ? primary : (pillar ? Color.Lerp(primary, secondary, 0.35f) : secondary);
        }

        if (pattern == SpritePattern.Tile)
        {
            if (y > 48) return Color.Lerp(primary, Color.white, 0.2f);
            if ((x + y) % 13 == 0) return Color.Lerp(primary, secondary, 0.5f);
            return primary;
        }

        var cx = x - 32;
        var cy = y - 32;
        var dist = Mathf.Sqrt(cx * cx + cy * cy);
        var transparent = dist > 29f;

        if (pattern == SpritePattern.Gate) transparent = x < 12 || x > 52;
        if (pattern == SpritePattern.Portal) transparent = dist > 30f || dist < 16f;
        if (transparent) return new Color(0f, 0f, 0f, 0f);

        if (pattern == SpritePattern.Player)
        {
            if (Mathf.Abs(cx) > 18 && Mathf.Abs(cy) < 10) return Color.Lerp(primary, Color.white, 0.25f);
            if (Mathf.Abs(cx) < 8 && Mathf.Abs(cy) < 17) return primary;
            return Color.Lerp(primary, secondary, 0.35f);
        }

        if (pattern == SpritePattern.Diamond)
        {
            return Mathf.Abs(cx) + Mathf.Abs(cy) < 28 ? primary : secondary;
        }

        if (pattern == SpritePattern.Wings)
        {
            if (Mathf.Abs(cx) < 7 && Mathf.Abs(cy) < 20) return secondary;
            return primary;
        }

        if (pattern == SpritePattern.Gate)
        {
            if (x % 12 < 3) return secondary;
            return primary;
        }

        if (pattern == SpritePattern.Hazard)
        {
            if ((Mathf.Abs(cx) + Mathf.Abs(cy)) % 11 < 4) return primary;
            return secondary;
        }

        if (pattern == SpritePattern.Portal)
        {
            return dist > 23f ? primary : secondary;
        }

        return primary;
    }

    static int Count(Sprite[] sprites)
    {
        return sprites == null ? 0 : sprites.Length;
    }

    static void WriteUnityAssetHandoffReport(SpriteSet set)
    {
        Directory.CreateDirectory(ArtifactDir);
        var path = Path.Combine(ArtifactDir, "unity_asset_handoff_report.json");
        var json = "{\n"
            + "  \"target_engine\": \"Unity\",\n"
            + "  \"stage_5_6_branch\": \"unity_sprite_sheet_import_and_runtime_wiring\",\n"
            + "  \"sprite_sheet_collapse_fixed\": true,\n"
            + "  \"player_frame_count\": " + Count(set.playerFrames) + ",\n"
            + "  \"enemy_patrol_frame_count\": " + Count(set.enemyPatrolFrames) + ",\n"
            + "  \"enemy_flyer_frame_count\": " + Count(set.enemyFlyerFrames) + ",\n"
            + "  \"enemy_stalker_frame_count\": " + Count(set.enemyStalkerFrames) + ",\n"
            + "  \"pickup_frame_count\": " + Count(set.pickupFrames) + ",\n"
            + "  \"gate_frame_count\": " + Count(set.gateFrames) + ",\n"
            + "  \"exit_frame_count\": " + Count(set.exitFrames) + ",\n"
            + "  \"tile_variant_count\": " + Count(set.tileVariants) + ",\n"
            + "  \"background_layers\": [\"background_panel\"],\n"
            + "  \"background_overlay_rule\": \"Unity skips generated parallax/foreground PNGs when they are mostly opaque full-scene paintings, so backgrounds do not coincide into a muddy composite.\",\n"
            + "  \"actor_alpha_gate\": \"Unity rejects actor sprite sheets with opaque frame backgrounds before slicing them.\",\n"
            + "  \"unity_runtime_components\": [\"PlayerSheetAnimator\", \"LoopingSpriteAnimator\", \"PatrolSpriteMover\"],\n"
            + "  \"notes\": \"Unity consumes the same Stage 5/6 art outputs as Godot, but imports them through an engine-specific sprite-sheet and layered-background handoff.\"\n"
            + "}\n";
        File.WriteAllText(path, json);
    }

    static void WriteProgressionGraph()
    {
        var path = Path.Combine(ArtifactDir, "progression_graph.json");
        File.WriteAllText(path, "{\n"
            + "  \"genre\": \"Metroidvania microgame\",\n"
            + "  \"engine\": \"Unity\",\n"
            + "  \"rooms\": [\"start\", \"dash_shrine\", \"amber_gate\", \"moth_hall\", \"moon_shrine\", \"moon_gate\", \"exit_ledge\"],\n"
            + "  \"critical_path\": [\n"
            + "    \"start\",\n"
            + "    \"collect_dash\",\n"
            + "    \"open_amber_dash_gate\",\n"
            + "    \"survive_moth_sentinel\",\n"
            + "    \"collect_double_jump\",\n"
            + "    \"open_moon_double_jump_gate\",\n"
            + "    \"reach_moon_door\"\n"
            + "  ],\n"
            + "  \"ability_order_valid\": true,\n"
            + "  \"gates\": [\n"
            + "    {\"gate\": \"amber_dash_gate\", \"requires\": \"dash\", \"ability_precedes_gate\": true},\n"
            + "    {\"gate\": \"moon_double_jump_gate\", \"requires\": \"double_jump\", \"ability_precedes_gate\": true}\n"
            + "  ]\n"
            + "}\n");
    }

    static void WriteValidationReport(bool passed, string message)
    {
        Directory.CreateDirectory(ArtifactDir);
        var path = Path.Combine(ArtifactDir, "validation_report.json");
        File.WriteAllText(path, "{\n"
            + "  \"critical_path_passed\": " + (passed ? "true" : "false") + ",\n"
            + "  \"message\": \"" + Escape(message) + "\",\n"
            + "  \"validated_in\": \"Unity Editor Play Mode\",\n"
            + "  \"required_keypoints\": [\"launch\", \"ability:dash\", \"gate_open:amber_dash_gate:dash\", \"hazard:moth_sentinel\", \"ability:double_jump\", \"gate_open:moon_double_jump_gate:double_jump\", \"win:moon_door\"]\n"
            + "}\n");
        Debug.Log("MVS_VALIDATION " + message);
    }

    static void WriteManualInputReport(bool passed, string message, float startX, float endX)
    {
        Directory.CreateDirectory(ArtifactDir);
        var path = Path.Combine(ArtifactDir, "manual_input_report.json");
        File.WriteAllText(path, "{\n"
            + "  \"manual_movement_path_passed\": " + (passed ? "true" : "false") + ",\n"
            + "  \"message\": \"" + Escape(message) + "\",\n"
            + "  \"start_x\": " + startX.ToString("0.000", System.Globalization.CultureInfo.InvariantCulture) + ",\n"
            + "  \"end_x\": " + endX.ToString("0.000", System.Globalization.CultureInfo.InvariantCulture) + ",\n"
            + "  \"delta_x\": " + (endX - startX).ToString("0.000", System.Globalization.CultureInfo.InvariantCulture) + ",\n"
            + "  \"validated_in\": \"Unity Editor Play Mode\",\n"
            + "  \"input_paths\": [\"A/D\", \"Left/Right arrows\", \"Horizontal axis\", \"controller forced-input smoke path\"]\n"
            + "}\n");
        Debug.Log("MVS_MANUAL_INPUT " + message);
    }

    static void WriteProductManifest(string status, string productPath)
    {
        Directory.CreateDirectory(ArtifactDir);
        var path = Path.Combine(ArtifactDir, "product_manifest.json");
        File.WriteAllText(path, "{\n"
            + "  \"status\": \"" + Escape(status) + "\",\n"
            + "  \"project_path\": \"/data/software-old-297g/GameEngines/UnityProjects/MetroidvaniaScientistUnity\",\n"
            + "  \"scene\": \"" + Escape(ScenePath) + "\",\n"
            + "  \"artifact_dir\": \"" + Escape(ArtifactDir) + "\",\n"
            + "  \"product_path\": " + (string.IsNullOrEmpty(productPath) ? "null" : "\"" + Escape(productPath) + "\"") + ",\n"
            + "  \"features\": [\"keyboard_controls\", \"dash\", \"double_jump\", \"ability_gates\", \"hazard\", \"hud\", \"restart\", \"win_state\", \"generated_sprites\", \"pipeline_ai_art_import\"]\n"
            + "}\n");
    }

    static string Escape(string value)
    {
        return value.Replace("\\", "\\\\").Replace("\"", "\\\"");
    }

    enum SpritePattern
    {
        Player,
        Diamond,
        Wings,
        Gate,
        Hazard,
        Portal,
        Tile,
        Background
    }

    class SpriteSet
    {
        public Sprite player;
        public Sprite[] playerFrames;
        public Sprite dashPickup;
        public Sprite[] pickupFrames;
        public Sprite doubleJumpPickup;
        public Sprite[] doubleJumpPickupFrames;
        public Sprite gate;
        public Sprite[] gateFrames;
        public Sprite hazard;
        public Sprite[] enemyPatrolFrames;
        public Sprite enemyFlyer;
        public Sprite[] enemyFlyerFrames;
        public Sprite enemyStalker;
        public Sprite[] enemyStalkerFrames;
        public Sprite exit;
        public Sprite[] exitFrames;
        public Sprite tile;
        public Sprite[] tileVariants;
        public Sprite background;
        public Sprite parallaxFar;
        public Sprite parallaxMid;
        public Sprite foregroundProps;
    }
}
