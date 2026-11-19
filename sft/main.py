## For this project, I am planning on loading a model in python and then fine-tuning on a specific dataset and then creating a reinforcement learning agent that would interact with the envivronment and see if it can learn to do better than the fine-tuned model


# importing necessary libraries
import transformers
import torch
import datasets


## loading the model
model_name = "EleutherAI/pythia-410m"
tokenizer = transformers.AutoTokenizer.from_pretrained(model_name)
model = transformers.AutoModelForCausalLM.from_pretrained(model_name)

## loading the dataset
dataset = datasets.load_dataset("databricks/databricks-dolly-15k")
print(dataset["train"][0])
