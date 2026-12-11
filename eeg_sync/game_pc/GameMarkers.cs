// LSL marker sender for a Unity driving game (runs on the GAME PC).
//
// Setup:
//   1. Add the LSL4Unity package to the Unity project
//      (https://github.com/labstreaminglayer/LSL4Unity) - it provides LSL.cs and liblsl.
//   2. Put this script on an empty GameObject in the driving scene.
//   3. Call the methods from your game code, e.g.
//        GameMarkers.Instance.Disturbance("pedestrian");
//        GameMarkers.Instance.Send("brake_response");
//
// Marker names must match the Python side: game_start, game_end,
// disturbance_<type>, brake_response, steer_response.

using UnityEngine;
using LSL;

public class GameMarkers : MonoBehaviour
{
    public static GameMarkers Instance { get; private set; }

    public string streamName = "DrivingGameMarkers";
    public string sourceId = "driving_game_pc1";

    [Tooltip("Pedal input (0..1) above which a brake response marker is sent once per disturbance")]
    public float brakeThreshold = 0.2f;

    private StreamOutlet outlet;
    private readonly string[] sample = new string[1];
    private bool waitingForBrake = false;

    void Awake()
    {
        Instance = this;
        var info = new StreamInfo(streamName, "Markers", 1, LSL.LSL.IRREGULAR_RATE,
                                  channel_format_t.cf_string, sourceId);
        outlet = new StreamOutlet(info);
    }

    void Start()  { Send("game_start"); }
    void OnApplicationQuit() { Send("game_end"); }

    public void Send(string marker)
    {
        sample[0] = marker;
        outlet.push_sample(sample, LSL.LSL.local_clock());
        Debug.Log($"[LSL] {marker}");
    }

    // Call this in the same frame the disturbance becomes visible.
    public void Disturbance(string type)
    {
        Send("disturbance_" + type);
        waitingForBrake = true;
    }

    // Call every frame with your brake pedal value (0..1) to auto-mark the reaction.
    public void ReportBrake(float pedal)
    {
        if (waitingForBrake && pedal > brakeThreshold)
        {
            Send("brake_response");
            waitingForBrake = false;
        }
    }
}
