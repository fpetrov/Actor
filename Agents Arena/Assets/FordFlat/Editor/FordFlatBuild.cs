using Actor.Presentation.FordOrbit.Editor;
using UnityEditor;
using UnityEditor.SceneManagement;

namespace Actor.Presentation.FordFlat.Editor
{
    public static class FordFlatBuild
    {
        internal const string Scene = "Assets/FordFlat/Scenes/FordFlatVillage.unity";

        [MenuItem("ACTOR/Ford/Play Bell at the Ford")]
        public static void Play()
        {
            if (EditorApplication.isPlayingOrWillChangePlaymode || !EditorSceneManager.SaveCurrentModifiedScenesIfUserWantsTo()) return;
            EditorSceneManager.OpenScene(Scene);
            EditorApplication.EnterPlaymode();
        }

        [MenuItem("ACTOR/Ford/Build flat village for macOS")]
        public static void Build()
        {
            FordOrbitMacBuild.BuildScene(Scene, "Bell at the Ford 2D", "com.actor.ford.flat",
                "-fordFlatPlayer", "../build/ford-flat");
        }
    }
}
