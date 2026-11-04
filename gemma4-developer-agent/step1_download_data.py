"""Step 1: Pull the competition data (~22 GB) straight into a Modal volume.

Setup once:
    1. Accept the rules on the competition page (entry gate closes 25 Nov 2026).
    2. kaggle.com -> Settings -> API -> "Create New Token" (a KGAT_... token).
    3. uv run modal secret create kaggle KAGGLE_API_TOKEN=KGAT_...

Run with:  uv run modal run step1_download_data.py

Why on Modal and not the laptop: every later step (baseline runs, trajectory
generation, LoRA training) happens on Modal GPUs, so the data should live next
to them. Downloading 22 GB once into a volume beats re-uploading it per run.
"""

import modal

app = modal.App("gemma4-dev-agent-data")
data_vol = modal.Volume.from_name("gemma4-dev-agent-data", create_if_missing=True)
image = modal.Image.debian_slim(python_version="3.12").apt_install("unzip").pip_install("kaggle", "six")  # kaggle 2.2.5 imports six without declaring it

COMPETITION = "gemma-4-developer-agent"
# The scoring harness (swegemma, adk-submission, adk-eval-core) is not in the competition
# data; the organizers publish its wheels as a separate dataset.
WHEELHOUSE = "metric/gemma-4-developer-agent-wheelhouse"


@app.function(
    image=image,
    volumes={"/data": data_vol},
    secrets=[modal.Secret.from_name("kaggle")],
    timeout=60 * 60 * 2,
)
def download():
    import os
    import subprocess

    if os.path.exists("/data/.done"):
        print("Already downloaded; delete /data/.done to force a refresh.")
    else:
        # Download and extract inside the volume itself: Modal's ephemeral disk has a
        # 512 GiB minimum request, and the volume has room for the zip plus its contents.
        subprocess.run(["kaggle", "competitions", "download", "-c", COMPETITION, "-p", "/data/_zip"], check=True)
        subprocess.run("unzip -q -o /data/_zip/*.zip -d /data && rm -rf /data/_zip", shell=True, check=True)
        open("/data/.done", "w").close()
        data_vol.commit()

    if not os.path.exists("/data/wheelhouse/.done"):
        subprocess.run(["kaggle", "datasets", "download", "-d", WHEELHOUSE, "-p", "/data/wheelhouse", "--unzip"], check=True)
        open("/data/wheelhouse/.done", "w").close()
        data_vol.commit()

    # Top-level layout (the per-repo graphs/embeddings/snapshots would flood the output).
    subprocess.run("cd /data && ls && wc -l tasks.jsonl && ls sample_submission", shell=True)
    subprocess.run("cd /data/wheelhouse && find . -maxdepth 2 | sort | head -80", shell=True)


@app.local_entrypoint()
def main():
    download.remote()
