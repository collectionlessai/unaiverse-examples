import argparse
from unaiverse.agent import Agent
from unaiverse.modules.utils import HumanModule
from unaiverse.networking.node.node import Node
from unaiverse.custom import GenException, Custom

# Parsing command line
parser = argparse.ArgumentParser(description="Human interface to UNaIVERSE (Python)")
parser.add_argument("--node", type=str, required=False, help="Name of the node where to run this agent",
                    default="HumanPythonAlt")
group = parser.add_mutually_exclusive_group()
group.add_argument("--world", type=str, help="Name of the target world")
group.add_argument("--agent", type=str, help="Name of the target agent")
parser.add_argument("--no_img", action="store_true",
                    help="Keep the webcam off; a picture given to /send leaves as a file")
parser.add_argument("--no_file", action="store_true", help="Send no files")
parser.add_argument("--text_only", action="store_true", help="Send text only: no images and no files")
cmd_args = parser.parse_args()
Custom.SKIP_WAS_ALIVE_CHECK = True

# What the person can send: the module gives back its inputs in the same order, so inputs and outputs must match
sent = ["text"]
if not (cmd_args.no_img or cmd_args.text_only):
    sent.append("img")
if not (cmd_args.no_file or cmd_args.text_only):
    sent.append("file")

# Agent ("all" is there to receive anything, whatever can be sent)
agent = Agent(proc=HumanModule(), proc_inputs=[*sent, "all"], proc_outputs=sent)

# Node hosting agent
node_agent = Node(agent, node_name=cmd_args.node, hidden=False, clock_delta=1. / 25.)

# Running node
try:
    if cmd_args.agent:
        node_agent.run(get_in_touch=cmd_args.agent, interact_mode=True)
    elif cmd_args.world:
        node_agent.run(join_world=cmd_args.world, interact_mode=True)
    else:
        node_agent.run(interact_mode=True)
except GenException as e:
    print(e)
