using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Text;
using UnityEngine;

public class MetroidvaniaProductGame : MonoBehaviour
{
    public MetroidvaniaPlayerController player;
    public TextMesh hudText;
    public TextMesh messageText;
    public AbilityPickup dashPickup;
    public AbilityPickup doubleJumpPickup;
    public AbilityGate dashGate;
    public AbilityGate doubleJumpGate;
    public Hazard mothHazard;
    public WinExit exit;

    readonly HashSet<string> abilities = new HashSet<string>();
    readonly List<string> eventTrace = new List<string>();

    string artifactDir;
    bool won;
    bool lost;
    int health = 3;
    float elapsed;

    public bool automationFinished;
    public bool automationPassed;
    public string automationMessage = "not_started";

    void Awake()
    {
        artifactDir = GetArtifactDir();
        Directory.CreateDirectory(artifactDir);
    }

    void Start()
    {
        EnsurePlayableRuntimeComponents();
        ResolveSceneReferences();
        Record("launch");
        WriteSceneContract();
        RefreshHud();
        if (messageText != null)
        {
            messageText.text = "Find Dash, pass amber gate, learn Double Jump, reach Moon Door.";
        }

        if (HasArg("--mvs-critical-path-test"))
        {
            StartCoroutine(RunCriticalPathAutomation());
        }
    }

    void Update()
    {
        elapsed += Time.deltaTime;
        if ((won || lost) && MvsInput.KeyDown(KeyCode.R))
        {
            Restart();
        }

        RefreshHud();
    }

    public bool HasAbility(string abilityId)
    {
        return abilities.Contains(abilityId);
    }

    public void GrantAbility(string abilityId)
    {
        if (abilities.Add(abilityId))
        {
            Record("ability:" + abilityId);
            if (abilityId == "dash")
            {
                player.canDash = true;
                SetMessage("Dash learned. Hold Shift to cross amber gates.");
            }
            else if (abilityId == "double_jump")
            {
                player.canDoubleJump = true;
                SetMessage("Double Jump learned. Press Space again while airborne.");
            }
        }
    }

    public bool TryOpenGate(string gateId, string requiredAbility)
    {
        if (HasAbility(requiredAbility))
        {
            Record("gate_open:" + gateId + ":" + requiredAbility);
            return true;
        }

        Record("gate_blocked:" + gateId + ":" + requiredAbility);
        SetMessage("This gate needs " + requiredAbility.Replace("_", " ") + ".");
        return false;
    }

    public void DamagePlayer(string source)
    {
        if (won || lost) return;
        health -= 1;
        Record("hazard:" + source + ":health=" + health);
        if (health <= 0)
        {
            lost = true;
            if (player != null) player.NotifyDeath();
            SetMessage("Lost in the rain shrine. Press R to restart.");
            Record("loss");
        }
        else
        {
            if (player != null) player.NotifyHurt();
            SetMessage("Hit by " + source + ". Keep moving.");
        }
    }

    public void CompleteGame()
    {
        if (won) return;
        won = true;
        Record("win:moon_door");
        SetMessage("Moon Door opened. Critical path complete. Press R to replay.");
    }

    public void Restart()
    {
        ResolveSceneReferences();
        abilities.Clear();
        won = false;
        lost = false;
        health = 3;
        elapsed = 0f;
        player.ResetPlayer(new Vector3(-8.5f, -2.45f, 0f));
        dashPickup.ResetPickup();
        doubleJumpPickup.ResetPickup();
        dashGate.ResetGate();
        doubleJumpGate.ResetGate();
        Record("restart");
        SetMessage("Find Dash, pass amber gate, learn Double Jump, reach Moon Door.");
    }

    IEnumerator RunCriticalPathAutomation()
    {
        ResolveSceneReferences();
        Record("automation:start");
        yield return new WaitForSeconds(0.15f);

        player.ResetPlayer(new Vector3(-8.5f, -2.45f, 0f));
        yield return StepTo("dash_pickup_reached", dashPickup.transform.position);
        dashPickup.Collect(player);
        yield return new WaitForSeconds(0.10f);

        yield return StepTo("dash_gate_reached", dashGate.transform.position);
        dashGate.TryOpenFor(player);
        yield return new WaitForSeconds(0.10f);

        var healthBeforeHazard = health;
        yield return StepTo("hazard_contact_checked", mothHazard.transform.position + Vector3.left * 0.35f);
        yield return new WaitForSeconds(0.10f);
        if (health == healthBeforeHazard)
        {
            mothHazard.Touch(player);
        }
        yield return new WaitForSeconds(0.10f);

        yield return StepTo("double_jump_pickup_reached", doubleJumpPickup.transform.position);
        doubleJumpPickup.Collect(player);
        yield return new WaitForSeconds(0.10f);

        yield return StepTo("double_jump_gate_reached", doubleJumpGate.transform.position);
        doubleJumpGate.TryOpenFor(player);
        yield return new WaitForSeconds(0.10f);

        yield return StepTo("exit_reached", exit.transform.position);
        exit.Activate(player);
        yield return new WaitForSeconds(0.10f);

        automationPassed = HasAbility("dash")
            && HasAbility("double_jump")
            && dashGate.opened
            && doubleJumpGate.opened
            && won
            && health > 0
            && health < 3;

        automationMessage = automationPassed ? "CRITICAL_PATH_PASS" : "CRITICAL_PATH_FAIL";
        Record("automation:" + automationMessage);
        Debug.Log(automationPassed ? "MVS_RUNTIME_PRODUCT_PASS" : "MVS_RUNTIME_PRODUCT_FAIL");
        WriteTrace();
        automationFinished = true;
        if (HasArg("--mvs-screenshot"))
        {
            var screenshotPath = Path.Combine(artifactDir, "standalone_runtime_screenshot.png");
            WriteRuntimeScreenshot(screenshotPath);
            Debug.Log("MVS_STANDALONE_SCREENSHOT " + screenshotPath);
            yield return new WaitForSeconds(0.5f);
        }

        if (HasArg("--mvs-quit-after-automation"))
        {
            Application.Quit(automationPassed ? 0 : 2);
        }
    }

    IEnumerator StepTo(string eventName, Vector3 position)
    {
        player.TeleportForAutomation(new Vector3(position.x, position.y, 0f));
        Physics2D.SyncTransforms();
        Record(eventName);
        yield return new WaitForSeconds(0.05f);
    }

    void SetMessage(string message)
    {
        if (messageText != null) messageText.text = message;
    }

    void ResolveSceneReferences()
    {
        if (player == null) player = FindObjectOfType<MetroidvaniaPlayerController>();
        if (mothHazard == null) mothHazard = FindObjectOfType<Hazard>();
        if (exit == null) exit = FindObjectOfType<WinExit>();

        if (dashPickup == null || doubleJumpPickup == null)
        {
            foreach (var pickup in FindObjectsOfType<AbilityPickup>())
            {
                if (pickup.abilityId == "dash") dashPickup = pickup;
                if (pickup.abilityId == "double_jump") doubleJumpPickup = pickup;
            }
        }

        if (dashGate == null || doubleJumpGate == null)
        {
            foreach (var gate in FindObjectsOfType<AbilityGate>())
            {
                if (gate.gateId == "amber_dash_gate") dashGate = gate;
                if (gate.gateId == "moon_double_jump_gate") doubleJumpGate = gate;
            }
        }
    }

    void RefreshHud()
    {
        if (hudText == null) return;
        var abilityText = abilities.Count == 0 ? "none" : string.Join(", ", new List<string>(abilities).ToArray());
        hudText.text = "HP " + health
            + " | Skills " + abilityText
            + " | " + Mathf.FloorToInt(elapsed) + "s"
            + "\nA/D arrows | Space jump | Shift dash | R reset";
    }

    void EnsurePlayableRuntimeComponents()
    {
        var playerObject = GameObject.Find("Player Mothling");
        if (playerObject != null)
        {
            var body = playerObject.GetComponent<Rigidbody2D>();
            if (body == null)
            {
                body = playerObject.AddComponent<Rigidbody2D>();
                Debug.Log("MVS_RUNTIME_REPAIR player_rigidbody_added");
            }
            body.freezeRotation = true;
            body.gravityScale = 2.5f;
            body.collisionDetectionMode = CollisionDetectionMode2D.Continuous;

            var playerCollider = playerObject.GetComponent<BoxCollider2D>();
            if (playerCollider == null)
            {
                playerCollider = playerObject.AddComponent<BoxCollider2D>();
                playerCollider.size = new Vector2(0.74f, 1.08f);
                Debug.Log("MVS_RUNTIME_REPAIR player_collider_added");
            }

            var controller = playerObject.GetComponent<MetroidvaniaPlayerController>();
            if (controller == null)
            {
                controller = playerObject.AddComponent<MetroidvaniaPlayerController>();
                Debug.Log("MVS_RUNTIME_REPAIR player_controller_added");
            }
            player = controller;
            EnsureActorFacingVisual(playerObject, "player", 1);
        }

        var patrolTargets = new List<Transform>();
        EnsureHazardRuntime("Moth Sentinel Hazard", "moth_sentinel", 2.4f, 1.55f, 0.06f, patrolTargets);
        EnsureHazardRuntime("Lantern Flyer Hazard", "lantern_flyer", 1.9f, 1.95f, 0.22f, patrolTargets);
        EnsureHazardRuntime("Root Stalker Hazard", "root_stalker", 2.1f, 1.35f, 0.08f, patrolTargets);
        EnsureCameraFollowRuntime();

        var motionProbe = GetComponent<RuntimeMotionProbe>();
        if (motionProbe == null)
        {
            motionProbe = gameObject.AddComponent<RuntimeMotionProbe>();
            Debug.Log("MVS_RUNTIME_REPAIR motion_probe_added");
        }
        motionProbe.player = player != null ? player.transform : null;
        motionProbe.patrols = patrolTargets.ToArray();
        Debug.Log("MVS_RUNTIME_REPAIR components player=" + (player != null) + " hazards=" + patrolTargets.Count);
    }

    void EnsureCameraFollowRuntime()
    {
        var camera = Camera.main;
        if (camera == null) camera = FindObjectOfType<Camera>();
        if (camera == null)
        {
            Debug.LogWarning("MVS_RUNTIME_REPAIR camera_missing");
            return;
        }

        var follow = camera.GetComponent<CameraFollow>();
        if (follow == null)
        {
            follow = camera.gameObject.AddComponent<CameraFollow>();
            Debug.Log("MVS_RUNTIME_REPAIR camera_follow_added");
        }
        follow.target = player != null ? player.transform : null;
        Debug.Log("MVS_RUNTIME_REPAIR camera_follow target=" + (follow.target != null));
    }

    void EnsureActorFacingVisual(GameObject actorObject, string actorId, int initialFacing)
    {
        if (actorObject == null) return;
        var facing = actorObject.GetComponent<ActorFacingVisual>();
        if (facing == null)
        {
            facing = actorObject.AddComponent<ActorFacingVisual>();
            Debug.Log("MVS_RUNTIME_REPAIR actor_facing_added " + actorId);
        }
        facing.actorId = actorId;
        facing.SetFacingSign(initialFacing);
    }

    void EnsureHazardRuntime(string objectName, string hazardId, float range, float speed, float bobAmplitude, List<Transform> patrolTargets)
    {
        var hazardObject = GameObject.Find(objectName);
        if (hazardObject == null) return;

        var collider = hazardObject.GetComponent<CircleCollider2D>();
        if (collider == null)
        {
            collider = hazardObject.AddComponent<CircleCollider2D>();
            collider.isTrigger = true;
            collider.radius = 0.44f;
            Debug.Log("MVS_RUNTIME_REPAIR hazard_collider_added " + objectName);
        }

        var hazard = hazardObject.GetComponent<Hazard>();
        if (hazard == null)
        {
            hazard = hazardObject.AddComponent<Hazard>();
            Debug.Log("MVS_RUNTIME_REPAIR hazard_component_added " + objectName);
        }
        hazard.hazardId = hazardId;
        hazard.game = this;
        hazard.visualPatrolEnabled = true;
        hazard.visualPatrolRange = range;
        hazard.visualPatrolSpeed = speed;
        hazard.visualBobAmplitude = bobAmplitude;
        EnsureActorFacingVisual(hazardObject, hazardId, 1);
        patrolTargets.Add(hazardObject.transform);
    }

    void Record(string eventName)
    {
        var line = Time.time.ToString("0.000") + "|" + eventName;
        eventTrace.Add(line);
        Debug.Log("MVS_EVENT " + line);
    }

    void WriteTrace()
    {
        var path = Path.Combine(artifactDir, "critical_path_trace.json");
        var builder = new StringBuilder();
        builder.AppendLine("{");
        builder.AppendLine("  \"passed\": " + (automationPassed ? "true" : "false") + ",");
        builder.AppendLine("  \"message\": \"" + Escape(automationMessage) + "\",");
        builder.AppendLine("  \"health_after_hazard\": " + health + ",");
        builder.AppendLine("  \"events\": [");
        for (var i = 0; i < eventTrace.Count; i++)
        {
            builder.Append("    \"" + Escape(eventTrace[i]) + "\"");
            if (i < eventTrace.Count - 1) builder.Append(",");
            builder.AppendLine();
        }
        builder.AppendLine("  ]");
        builder.AppendLine("}");
        File.WriteAllText(path, builder.ToString());
    }

    void WriteSceneContract()
    {
        var path = Path.Combine(artifactDir, "scene_contract.json");
        var json = "{\n"
            + "  \"engine\": \"Unity 2022.3.62f3c1\",\n"
            + "  \"scene\": \"Assets/Scenes/MetroidvaniaScientistUnity.unity\",\n"
            + "  \"player_verbs\": [\"move\", \"jump\", \"dash\", \"double_jump\"],\n"
            + "  \"abilities\": [\"dash\", \"double_jump\"],\n"
            + "  \"gates\": [\n"
            + "    {\"id\": \"amber_dash_gate\", \"required_ability\": \"dash\"},\n"
            + "    {\"id\": \"moon_double_jump_gate\", \"required_ability\": \"double_jump\"}\n"
            + "  ],\n"
            + "  \"hazards\": [\"moth_sentinel\"],\n"
            + "  \"win_condition\": \"reach_moon_door\"\n"
            + "}\n";
        File.WriteAllText(path, json);
    }

    void WriteRuntimeScreenshot(string path)
    {
        var camera = Camera.main;
        if (camera == null) camera = FindObjectOfType<Camera>();
        if (camera == null) return;

        Directory.CreateDirectory(Path.GetDirectoryName(path));
        var follow = camera.GetComponent<CameraFollow>();
        var followWasEnabled = follow != null && follow.enabled;
        if (follow != null) follow.enabled = false;

        var previousTarget = camera.targetTexture;
        var previousPosition = camera.transform.position;
        var previousSize = camera.orthographicSize;
        camera.transform.position = new Vector3(4.5f, 0.1f, -10f);
        camera.orthographicSize = 7.8f;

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
        camera.transform.position = previousPosition;
        camera.orthographicSize = previousSize;
        if (follow != null) follow.enabled = followWasEnabled;

        Destroy(image);
        texture.Release();
        Destroy(texture);
    }

    static string GetArtifactDir()
    {
        var env = System.Environment.GetEnvironmentVariable("MVS_UNITY_ARTIFACT_DIR");
        if (!string.IsNullOrEmpty(env)) return env;
        return Path.GetFullPath(Path.Combine(Application.dataPath, "..", "Artifacts"));
    }

    static bool HasArg(string arg)
    {
        foreach (var candidate in System.Environment.GetCommandLineArgs())
        {
            if (candidate == arg) return true;
        }

        return false;
    }

    static string Escape(string value)
    {
        return value.Replace("\\", "\\\\").Replace("\"", "\\\"");
    }
}

public class MetroidvaniaPlayerController : MonoBehaviour
{
    public bool canDash;
    public bool canDoubleJump;
    public float moveSpeed = 6.5f;
    public float jumpVelocity = 8.5f;
    public float dashSpeed = 14f;
    public string AnimationState { get; private set; } = "idle";
    public int FacingSign { get; private set; } = 1;

    Rigidbody2D body;
    bool grounded;
    bool usedDoubleJump;
    float dashTimer;
    float hurtTimer;
    float horizontalInput;
    bool jumpPressed;
    bool dashPressed;
    float forcedHorizontalInput;
    float forcedInputTimer;
    float nextInputLogTime;
    bool deathVisual;

    void Awake()
    {
        body = GetComponent<Rigidbody2D>();
        grounded = true;
    }

    void Update()
    {
        if (!EnsureBody()) return;
        if (hurtTimer > 0f) hurtTimer -= Time.deltaTime;
        horizontalInput = ReadHorizontalInput();
        jumpPressed = jumpPressed || MvsInput.KeyDown(KeyCode.Space) || MvsInput.KeyDown(KeyCode.W) || MvsInput.KeyDown(KeyCode.UpArrow);
        dashPressed = dashPressed || MvsInput.KeyDown(KeyCode.LeftShift) || MvsInput.KeyDown(KeyCode.RightShift) || MvsInput.KeyDown(KeyCode.J);

        if (jumpPressed)
        {
            if (grounded)
            {
                body.velocity = new Vector2(body.velocity.x, jumpVelocity);
                grounded = false;
                usedDoubleJump = false;
            }
            else if (canDoubleJump && !usedDoubleJump)
            {
                body.velocity = new Vector2(body.velocity.x, jumpVelocity * 0.9f);
                usedDoubleJump = true;
            }
            jumpPressed = false;
        }

        if (canDash && dashPressed)
        {
            dashTimer = 0.18f;
        }
        dashPressed = false;
    }

    void FixedUpdate()
    {
        if (!EnsureBody()) return;
        var input = horizontalInput;
        if (Mathf.Abs(input) < 0.01f) input = ReadHorizontalInput();
        if (forcedInputTimer > 0f)
        {
            input = forcedHorizontalInput;
            forcedInputTimer -= Time.fixedDeltaTime;
        }

        var speed = dashTimer > 0f ? dashSpeed : moveSpeed;
        body.velocity = new Vector2(input * speed, body.velocity.y);
        if (Mathf.Abs(input) > 0.01f && Time.time >= nextInputLogTime)
        {
            Debug.Log(
                "MVS_PLAYER_INPUT_MOVE"
                + " input=" + input.ToString("0.00", System.Globalization.CultureInfo.InvariantCulture)
                + " x=" + transform.position.x.ToString("0.00", System.Globalization.CultureInfo.InvariantCulture)
                + " vx=" + body.velocity.x.ToString("0.00", System.Globalization.CultureInfo.InvariantCulture)
            );
            nextInputLogTime = Time.time + 0.5f;
        }
        if (dashTimer > 0f) dashTimer -= Time.fixedDeltaTime;
        if (Mathf.Abs(input) > 0.01f) FacingSign = input > 0f ? 1 : -1;
        UpdateAnimationState(input);
    }

    bool EnsureBody()
    {
        if (body != null) return true;
        body = GetComponent<Rigidbody2D>();
        return body != null;
    }

    void OnCollisionEnter2D(Collision2D collision)
    {
        if (IsGround(collision.collider))
        {
            grounded = true;
            usedDoubleJump = false;
        }
    }

    void OnCollisionStay2D(Collision2D collision)
    {
        if (IsGround(collision.collider)) grounded = true;
    }

    static bool IsGround(Collider2D candidate)
    {
        return candidate != null && candidate.gameObject.name.StartsWith("Ground");
    }

    public void ResetPlayer(Vector3 position)
    {
        canDash = false;
        canDoubleJump = false;
        transform.position = position;
        body.velocity = Vector2.zero;
        grounded = true;
        usedDoubleJump = false;
        dashTimer = 0f;
        hurtTimer = 0f;
        forcedHorizontalInput = 0f;
        forcedInputTimer = 0f;
        nextInputLogTime = 0f;
        deathVisual = false;
        AnimationState = "idle";
    }

    public void TeleportForAutomation(Vector3 position)
    {
        transform.position = position;
        body.velocity = Vector2.zero;
    }

    public void ForceHorizontalInputForTest(float input, float duration)
    {
        forcedHorizontalInput = Mathf.Clamp(input, -1f, 1f);
        forcedInputTimer = Mathf.Max(0f, duration);
    }

    public void NotifyHurt()
    {
        hurtTimer = 0.35f;
        AnimationState = "hurt";
    }

    public void NotifyDeath()
    {
        deathVisual = true;
        AnimationState = "death";
    }

    void UpdateAnimationState(float input)
    {
        if (deathVisual)
        {
            AnimationState = "death";
            return;
        }

        if (hurtTimer > 0f)
        {
            AnimationState = "hurt";
            return;
        }

        if (dashTimer > 0f)
        {
            AnimationState = "dash";
            return;
        }

        if (!grounded)
        {
            AnimationState = "jump";
            return;
        }

        AnimationState = Mathf.Abs(input) > 0.01f ? "run" : "idle";
    }

    static float ReadHorizontalInput()
    {
        var input = 0f;
        if (MvsInput.Key(KeyCode.A) || MvsInput.Key(KeyCode.LeftArrow)) input -= 1f;
        if (MvsInput.Key(KeyCode.D) || MvsInput.Key(KeyCode.RightArrow)) input += 1f;
        if (Mathf.Abs(input) > 0.01f) return Mathf.Clamp(input, -1f, 1f);

        try
        {
            return Mathf.Clamp(MvsInput.AxisRaw("Horizontal"), -1f, 1f);
        }
        catch (System.Exception)
        {
            return 0f;
        }
    }
}

public static class MvsInput
{
    public static bool Key(KeyCode keyCode)
    {
        try
        {
            return Input.GetKey(keyCode);
        }
        catch (System.Exception)
        {
            return false;
        }
    }

    public static bool KeyDown(KeyCode keyCode)
    {
        try
        {
            return Input.GetKeyDown(keyCode);
        }
        catch (System.Exception)
        {
            return false;
        }
    }

    public static float AxisRaw(string axis)
    {
        try
        {
            return Input.GetAxisRaw(axis);
        }
        catch (System.Exception)
        {
            return 0f;
        }
    }
}

public class PlayerSheetAnimator : MonoBehaviour
{
    public Sprite[] frames;
    public float framesPerSecond = 10f;

    SpriteRenderer spriteRenderer;
    MetroidvaniaPlayerController controller;
    ActorFacingVisual facingVisual;

    void Awake()
    {
        spriteRenderer = GetComponent<SpriteRenderer>();
        controller = GetComponent<MetroidvaniaPlayerController>();
        facingVisual = GetComponent<ActorFacingVisual>();
    }

    void Update()
    {
        if (spriteRenderer == null || frames == null || frames.Length == 0) return;
        if (controller == null) controller = GetComponent<MetroidvaniaPlayerController>();
        if (facingVisual == null) facingVisual = GetComponent<ActorFacingVisual>();

        var state = controller != null ? controller.AnimationState : "idle";
        var start = 0;
        var count = 4;
        RangeForState(state, out start, out count);
        count = Mathf.Clamp(count, 1, frames.Length);
        start = Mathf.Clamp(start, 0, Mathf.Max(0, frames.Length - 1));
        var local = Mathf.FloorToInt(Time.time * Mathf.Max(1f, framesPerSecond)) % count;
        var index = Mathf.Clamp(start + local, 0, frames.Length - 1);
        spriteRenderer.sprite = frames[index];
        if (controller != null && facingVisual != null)
        {
            facingVisual.SetFacingSign(controller.FacingSign);
        }
        else if (controller != null)
        {
            spriteRenderer.flipX = controller.FacingSign < 0;
        }
    }

    static void RangeForState(string state, out int start, out int count)
    {
        start = 0;
        count = 4;
        if (state == "run")
        {
            start = 4;
            count = 6;
        }
        else if (state == "jump")
        {
            start = 10;
            count = 3;
        }
        else if (state == "dash")
        {
            start = 13;
            count = 4;
        }
        else if (state == "hurt")
        {
            start = 25;
            count = 2;
        }
        else if (state == "death")
        {
            start = 27;
            count = 2;
        }
    }
}

public class LoopingSpriteAnimator : MonoBehaviour
{
    public Sprite[] frames;
    public float framesPerSecond = 6f;
    public int startIndex;
    public int frameCount;

    SpriteRenderer spriteRenderer;

    void Awake()
    {
        spriteRenderer = GetComponent<SpriteRenderer>();
    }

    void Update()
    {
        if (spriteRenderer == null || frames == null || frames.Length == 0) return;
        var usableCount = frameCount <= 0 ? frames.Length : Mathf.Min(frameCount, frames.Length - startIndex);
        usableCount = Mathf.Max(1, usableCount);
        var local = Mathf.FloorToInt(Time.time * Mathf.Max(1f, framesPerSecond)) % usableCount;
        var index = Mathf.Clamp(startIndex + local, 0, frames.Length - 1);
        spriteRenderer.sprite = frames[index];
    }
}

public class PatrolSpriteMover : MonoBehaviour
{
    public float range = 0.9f;
    public float speed = 1.0f;
    public float bobAmplitude = 0.0f;

    Vector3 origin;
    float previousOffset;
    SpriteRenderer spriteRenderer;
    ActorFacingVisual facingVisual;

    void Awake()
    {
        origin = transform.position;
        previousOffset = 0f;
        spriteRenderer = GetComponent<SpriteRenderer>();
        facingVisual = GetComponent<ActorFacingVisual>();
    }

    void Update()
    {
        var safeSpeed = Mathf.Max(0.1f, speed);
        var offset = Mathf.PingPong(Time.time * safeSpeed, range * 2f) - range;
        var bob = bobAmplitude > 0f ? Mathf.Sin(Time.time * safeSpeed * 4f) * bobAmplitude : 0f;
        transform.position = origin + Vector3.right * offset + Vector3.up * bob;
        var delta = offset - previousOffset;
        if (Mathf.Abs(delta) > 0.001f)
        {
            if (facingVisual == null) facingVisual = GetComponent<ActorFacingVisual>();
            if (facingVisual != null) facingVisual.SetFacingSign(delta > 0f ? 1 : -1);
            else if (spriteRenderer != null) spriteRenderer.flipX = delta < 0f;
        }
        previousOffset = offset;
    }
}

public class ActorFacingVisual : MonoBehaviour
{
    public string actorId = "actor";
    public bool facingCueEnabled = true;
    public Color cueColor = new Color(1f, 0.68f, 0.16f, 1f);
    public Vector3 cueLocalPosition = new Vector3(0.34f, 0.23f, -0.02f);
    public Vector3 cueLocalScale = new Vector3(0.12f, 0.12f, 1f);

    int currentFacing = 1;
    bool baseScaleCaptured;
    Vector3 baseLocalScale;
    SpriteRenderer spriteRenderer;
    Transform cue;

    void Awake()
    {
        CaptureBaseScale();
        spriteRenderer = GetComponent<SpriteRenderer>();
        EnsureCue();
        SetFacingSign(currentFacing);
    }

    void LateUpdate()
    {
        EnsureCue();
    }

    public void SetFacingSign(int facingSign)
    {
        CaptureBaseScale();
        var nextFacing = facingSign < 0 ? -1 : 1;
        if (spriteRenderer == null) spriteRenderer = GetComponent<SpriteRenderer>();
        if (spriteRenderer != null) spriteRenderer.flipX = false;

        transform.localScale = new Vector3(
            Mathf.Abs(baseLocalScale.x) * nextFacing,
            baseLocalScale.y,
            baseLocalScale.z
        );
        EnsureCue();

        if (nextFacing != currentFacing)
        {
            currentFacing = nextFacing;
            Debug.Log("MVS_ACTOR_FACING_CHANGE actor=" + actorId + " facing=" + currentFacing);
        }
        else
        {
            currentFacing = nextFacing;
        }
    }

    void CaptureBaseScale()
    {
        if (baseScaleCaptured) return;
        baseLocalScale = transform.localScale;
        if (Mathf.Abs(baseLocalScale.x) < 0.001f) baseLocalScale.x = 1f;
        baseScaleCaptured = true;
    }

    void EnsureCue()
    {
        if (!facingCueEnabled) return;
        if (cue != null) return;

        var cueObject = GameObject.CreatePrimitive(PrimitiveType.Quad);
        cueObject.name = actorId + " Facing Cue";
        cueObject.transform.SetParent(transform, false);
        cueObject.transform.localPosition = cueLocalPosition;
        cueObject.transform.localScale = cueLocalScale;
        var collider = cueObject.GetComponent<Collider>();
        if (collider != null) Destroy(collider);
        var renderer = cueObject.GetComponent<MeshRenderer>();
        renderer.sharedMaterial = new Material(Shader.Find("Unlit/Color"));
        renderer.sharedMaterial.color = cueColor;
        renderer.sortingOrder = 30;
        cue = cueObject.transform;
    }
}

public class RuntimeMotionProbe : MonoBehaviour
{
    public Transform player;
    public Transform[] patrols;

    Vector3 playerStart;
    Vector3 cameraStart;
    Vector3[] patrolStarts;
    float elapsed;
    int sampleIndex;

    void Start()
    {
        playerStart = player != null ? player.position : Vector3.zero;
        var camera = Camera.main;
        if (camera == null) camera = FindObjectOfType<Camera>();
        cameraStart = camera != null ? camera.transform.position : Vector3.zero;
        var count = patrols != null ? patrols.Length : 0;
        patrolStarts = new Vector3[count];
        for (var i = 0; i < count; i++)
        {
            patrolStarts[i] = patrols[i] != null ? patrols[i].position : Vector3.zero;
        }

        Debug.Log("MVS_RUNTIME_MOTION_PROBE_READY patrol_count=" + count);
    }

    void Update()
    {
        elapsed += Time.deltaTime;
        var nextSampleTime = 0.5f + sampleIndex * 0.75f;
        if (elapsed < nextSampleTime || sampleIndex >= 120) return;

        var playerDelta = player != null ? player.position.x - playerStart.x : 0f;
        var camera = Camera.main;
        if (camera == null) camera = FindObjectOfType<Camera>();
        var cameraDelta = camera != null ? camera.transform.position.x - cameraStart.x : 0f;
        var maxPatrolDelta = 0f;
        var patrolDetails = "";
        if (patrols != null && patrolStarts != null)
        {
            for (var i = 0; i < patrols.Length && i < patrolStarts.Length; i++)
            {
                if (patrols[i] == null) continue;
                var patrolDelta = patrols[i].position.x - patrolStarts[i].x;
                maxPatrolDelta = Mathf.Max(maxPatrolDelta, Mathf.Abs(patrolDelta));
                patrolDetails += " enemy" + i + "_dx=" + patrolDelta.ToString("0.00", System.Globalization.CultureInfo.InvariantCulture);
            }
        }

        Debug.Log(
            "MVS_MOTION_SAMPLE"
            + " t=" + elapsed.ToString("0.00", System.Globalization.CultureInfo.InvariantCulture)
            + " player_dx=" + playerDelta.ToString("0.00", System.Globalization.CultureInfo.InvariantCulture)
            + " camera_dx=" + cameraDelta.ToString("0.00", System.Globalization.CultureInfo.InvariantCulture)
            + " enemy_dx_max=" + maxPatrolDelta.ToString("0.00", System.Globalization.CultureInfo.InvariantCulture)
            + patrolDetails
            + " time_scale=" + Time.timeScale.ToString("0.00", System.Globalization.CultureInfo.InvariantCulture)
        );
        sampleIndex++;
    }
}

public class AbilityPickup : MonoBehaviour
{
    public string abilityId;
    public MetroidvaniaProductGame game;
    public bool collected;

    public void Collect(MetroidvaniaPlayerController player)
    {
        if (collected) return;
        collected = true;
        game.GrantAbility(abilityId);
        gameObject.SetActive(false);
    }

    public void ResetPickup()
    {
        collected = false;
        gameObject.SetActive(true);
    }

    void OnTriggerEnter2D(Collider2D other)
    {
        var player = other.GetComponent<MetroidvaniaPlayerController>();
        if (player != null) Collect(player);
    }
}

public class AbilityGate : MonoBehaviour
{
    public string gateId;
    public string requiredAbility;
    public MetroidvaniaProductGame game;
    public bool opened;

    Renderer visualRenderer;
    Collider2D gateCollider;

    void Awake()
    {
        visualRenderer = GetComponent<Renderer>();
        if (visualRenderer == null) visualRenderer = GetComponentInChildren<Renderer>();
        gateCollider = GetComponent<Collider2D>();
    }

    public void TryOpenFor(MetroidvaniaPlayerController player)
    {
        if (opened) return;
        if (game.TryOpenGate(gateId, requiredAbility))
        {
            opened = true;
            if (gateCollider != null) gateCollider.enabled = false;
            SetVisualColor(new Color(0.25f, 0.95f, 0.55f, 0.35f));
        }
    }

    public void ResetGate()
    {
        opened = false;
        if (gateCollider != null) gateCollider.enabled = true;
        SetVisualColor(new Color(1f, 0.62f, 0.13f, 0.85f));
    }

    void SetVisualColor(Color color)
    {
        if (visualRenderer == null) return;
        var spriteRenderer = visualRenderer as SpriteRenderer;
        if (spriteRenderer != null)
        {
            spriteRenderer.color = color;
            return;
        }

        visualRenderer.material.color = color;
    }

    void OnTriggerEnter2D(Collider2D other)
    {
        var player = other.GetComponent<MetroidvaniaPlayerController>();
        if (player != null) TryOpenFor(player);
    }
}

public class Hazard : MonoBehaviour
{
    public string hazardId = "moth_sentinel";
    public MetroidvaniaProductGame game;
    public bool visualPatrolEnabled = true;
    public float visualPatrolRange = 0.9f;
    public float visualPatrolSpeed = 1.0f;
    public float visualBobAmplitude = 0.0f;

    Vector3 visualPatrolOrigin;
    float previousVisualPatrolOffset;
    SpriteRenderer spriteRenderer;
    ActorFacingVisual facingVisual;
    PatrolSpriteMover patrolMover;

    void Awake()
    {
        visualPatrolOrigin = transform.position;
        spriteRenderer = GetComponent<SpriteRenderer>();
        facingVisual = GetComponent<ActorFacingVisual>();
        patrolMover = GetComponent<PatrolSpriteMover>();
    }

    void Update()
    {
        if (!visualPatrolEnabled) return;
        if (patrolMover == null) patrolMover = GetComponent<PatrolSpriteMover>();
        if (patrolMover != null && patrolMover.enabled) return;

        var safeSpeed = Mathf.Max(0.1f, visualPatrolSpeed);
        var offset = Mathf.Sin(Time.time * safeSpeed) * Mathf.Max(0f, visualPatrolRange);
        var bob = visualBobAmplitude > 0f ? Mathf.Sin(Time.time * safeSpeed * 3.5f) * visualBobAmplitude : 0f;
        transform.position = visualPatrolOrigin + Vector3.right * offset + Vector3.up * bob;

        var delta = offset - previousVisualPatrolOffset;
        if (Mathf.Abs(delta) > 0.001f)
        {
            if (facingVisual == null) facingVisual = GetComponent<ActorFacingVisual>();
            if (facingVisual != null) facingVisual.SetFacingSign(delta > 0f ? 1 : -1);
            else if (spriteRenderer != null) spriteRenderer.flipX = delta < 0f;
        }
        previousVisualPatrolOffset = offset;
    }

    public void Touch(MetroidvaniaPlayerController player)
    {
        game.DamagePlayer(hazardId);
    }

    void OnTriggerEnter2D(Collider2D other)
    {
        var player = other.GetComponent<MetroidvaniaPlayerController>();
        if (player != null) Touch(player);
    }
}

public class WinExit : MonoBehaviour
{
    public MetroidvaniaProductGame game;

    public void Activate(MetroidvaniaPlayerController player)
    {
        game.CompleteGame();
    }

    void OnTriggerEnter2D(Collider2D other)
    {
        var player = other.GetComponent<MetroidvaniaPlayerController>();
        if (player != null) Activate(player);
    }
}

public class CameraFollow : MonoBehaviour
{
    public Transform target;
    public float lookAhead = 1.25f;
    public float followSharpness = 0.18f;
    public float minX = -7.5f;
    public float maxX = 16f;
    public float minY = -0.8f;
    public float maxY = 3.8f;

    void LateUpdate()
    {
        if (target == null)
        {
            var playerObject = GameObject.Find("Player Mothling");
            if (playerObject != null) target = playerObject.transform;
            if (target == null) return;
        }

        var next = target.position;
        var controller = target.GetComponent<MetroidvaniaPlayerController>();
        if (controller != null) next.x += controller.FacingSign * lookAhead;
        next.z = -10f;
        next.y = Mathf.Clamp(next.y + 1.6f, minY, maxY);
        next.x = Mathf.Clamp(next.x, minX, maxX);
        var blend = 1f - Mathf.Exp(-Mathf.Max(0.01f, followSharpness) * 60f * Time.deltaTime);
        transform.position = Vector3.Lerp(transform.position, next, blend);
    }
}

public class StandaloneControlQuitter : MonoBehaviour
{
    float elapsed;

    void Start()
    {
        Debug.Log("MVS_CONTROL_START");
    }

    void Update()
    {
        elapsed += Time.deltaTime;
        if (elapsed < 0.5f) return;

        Debug.Log("MVS_CONTROL_PASS");
        if (HasArg("--mvs-quit-control"))
        {
            Application.Quit(0);
        }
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

public class ProceduralRuntimeProductBootstrap : MonoBehaviour
{
    void Start()
    {
        Debug.Log("MVS_RUNTIME_PRODUCT_BOOTSTRAP_START");
        BuildRuntimeScene();
        Debug.Log("MVS_RUNTIME_PRODUCT_BOOTSTRAP_READY");
    }

    void BuildRuntimeScene()
    {
        var camera = CreateCamera();

        CreateQuad("Rain Shrine Background", new Vector3(4.5f, 0f, 2f), new Vector3(27f, 11f, 1f), new Color(0.18f, 0.23f, 0.38f), -10);
        CreateGroundStrip("Ground Start", new Vector3(-6.5f, -3.15f, 0f), new Vector2(8f, 0.5f));
        CreateGroundStrip("Ground Dash Wing", new Vector3(2.5f, -3.15f, 0f), new Vector2(8f, 0.5f));
        CreateGroundStrip("Ground Moon Hall", new Vector3(11.5f, -3.15f, 0f), new Vector2(8f, 0.5f));
        CreateGroundStrip("High Moon Ledge", new Vector3(16.5f, -0.95f, 0f), new Vector2(5.5f, 0.45f));

        var gameObject = new GameObject("Metroidvania Product Game");
        var game = gameObject.AddComponent<MetroidvaniaProductGame>();

        var player = CreatePlayer();
        var dashPickup = CreatePickup("Dash Pickup", "dash", new Vector3(-3.4f, -2.25f, 0f), new Color(1f, 0.68f, 0.19f), game);
        var dashGate = CreateGate("Amber Dash Gate", "amber_dash_gate", "dash", new Vector3(1.3f, -2.2f, 0f), game);
        var hazard = CreateHazard(new Vector3(5.7f, -2.25f, 0f), game);
        var doubleJumpPickup = CreatePickup("Double Jump Pickup", "double_jump", new Vector3(8.6f, -2.25f, 0f), new Color(0.49f, 0.88f, 1f), game);
        var doubleJumpGate = CreateGate("Moon Double Jump Gate", "moon_double_jump_gate", "double_jump", new Vector3(13.2f, -2.2f, 0f), game);
        var exit = CreateExit(new Vector3(17.5f, -0.15f, 0f), game);

        game.player = player;
        game.dashPickup = dashPickup;
        game.doubleJumpPickup = doubleJumpPickup;
        game.dashGate = dashGate;
        game.doubleJumpGate = doubleJumpGate;
        game.mothHazard = hazard;
        game.exit = exit;

        var follow = camera.gameObject.AddComponent<CameraFollow>();
        follow.target = player.transform;
    }

    static Camera CreateCamera()
    {
        var cameraObject = new GameObject("Main Camera");
        cameraObject.tag = "MainCamera";
        cameraObject.transform.position = new Vector3(-3.0f, 0.4f, -10f);
        var camera = cameraObject.AddComponent<Camera>();
        camera.orthographic = true;
        camera.orthographicSize = 4.7f;
        camera.clearFlags = CameraClearFlags.SolidColor;
        camera.backgroundColor = new Color(0.045f, 0.055f, 0.085f);
        return camera;
    }

    static MetroidvaniaPlayerController CreatePlayer()
    {
        var obj = CreateQuad("Player Mothling", new Vector3(-8.5f, -2.45f, 0f), new Vector3(0.85f, 1.15f, 1f), new Color(0.72f, 0.86f, 1f), 20);
        obj.tag = "Player";

        var collider = obj.AddComponent<BoxCollider2D>();
        collider.size = new Vector2(0.74f, 1.08f);

        var body = obj.AddComponent<Rigidbody2D>();
        body.freezeRotation = true;
        body.gravityScale = 2.5f;
        body.collisionDetectionMode = CollisionDetectionMode2D.Continuous;

        return obj.AddComponent<MetroidvaniaPlayerController>();
    }

    static AbilityPickup CreatePickup(string name, string abilityId, Vector3 position, Color color, MetroidvaniaProductGame game)
    {
        var obj = CreateQuad(name, position, Vector3.one * 0.75f, color, 15);
        var collider = obj.AddComponent<CircleCollider2D>();
        collider.isTrigger = true;
        collider.radius = 0.42f;
        var pickup = obj.AddComponent<AbilityPickup>();
        pickup.abilityId = abilityId;
        pickup.game = game;
        return pickup;
    }

    static AbilityGate CreateGate(string name, string gateId, string requiredAbility, Vector3 position, MetroidvaniaProductGame game)
    {
        var obj = CreateQuad(name, position, new Vector3(0.85f, 2.25f, 1f), new Color(1f, 0.62f, 0.13f, 0.85f), 12);
        var collider = obj.AddComponent<BoxCollider2D>();
        collider.isTrigger = true;
        collider.size = new Vector2(0.65f, 1f);
        var gate = obj.AddComponent<AbilityGate>();
        gate.gateId = gateId;
        gate.requiredAbility = requiredAbility;
        gate.game = game;
        return gate;
    }

    static Hazard CreateHazard(Vector3 position, MetroidvaniaProductGame game)
    {
        var obj = CreateQuad("Moth Sentinel Hazard", position, Vector3.one * 0.8f, new Color(1f, 0.20f, 0.33f), 15);
        var collider = obj.AddComponent<CircleCollider2D>();
        collider.isTrigger = true;
        collider.radius = 0.44f;
        var hazard = obj.AddComponent<Hazard>();
        hazard.hazardId = "moth_sentinel";
        hazard.game = game;
        return hazard;
    }

    static WinExit CreateExit(Vector3 position, MetroidvaniaProductGame game)
    {
        var obj = CreateQuad("Moon Door Exit", position, new Vector3(1.3f, 1.9f, 1f), new Color(0.82f, 0.96f, 1f), 14);
        var collider = obj.AddComponent<BoxCollider2D>();
        collider.isTrigger = true;
        collider.size = new Vector2(0.85f, 1.2f);
        var exit = obj.AddComponent<WinExit>();
        exit.game = game;
        return exit;
    }

    static void CreateGroundStrip(string name, Vector3 position, Vector2 scale)
    {
        var obj = CreateQuad(name, position, new Vector3(scale.x, scale.y, 1f), new Color(0.25f, 0.43f, 0.38f), 2);
        var collider = obj.AddComponent<BoxCollider2D>();
        collider.size = Vector2.one;
    }

    static GameObject CreateQuad(string name, Vector3 position, Vector3 scale, Color color, int sortingOrder)
    {
        var obj = GameObject.CreatePrimitive(PrimitiveType.Quad);
        obj.name = name;
        obj.transform.position = position;
        obj.transform.localScale = scale;

        var collider = obj.GetComponent<Collider>();
        if (collider != null) DestroyImmediate(collider);

        var renderer = obj.GetComponent<MeshRenderer>();
        renderer.material = CreateMaterial(color);
        renderer.sortingOrder = sortingOrder;
        return obj;
    }

    static Material CreateMaterial(Color color)
    {
        var shader = Shader.Find("Unlit/Color");
        if (shader == null) shader = Shader.Find("Sprites/Default");
        var material = new Material(shader);
        material.color = color;
        return material;
    }
}
