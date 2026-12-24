"""
       █████  █████ ██████   █████           █████ █████   █████ ██████████ ███████████    █████████  ██████████
      ░░███  ░░███ ░░██████ ░░███           ░░███ ░░███   ░░███ ░░███░░░░░█░░███░░░░░███  ███░░░░░███░░███░░░░░█
       ░███   ░███  ░███░███ ░███   ██████   ░███  ░███    ░███  ░███  █ ░  ░███    ░███ ░███    ░░░  ░███  █ ░ 
       ░███   ░███  ░███░░███░███  ░░░░░███  ░███  ░███    ░███  ░██████    ░██████████  ░░█████████  ░██████   
       ░███   ░███  ░███ ░░██████   ███████  ░███  ░░███   ███   ░███░░█    ░███░░░░░███  ░░░░░░░░███ ░███░░█   
       ░███   ░███  ░███  ░░█████  ███░░███  ░███   ░░░█████░    ░███ ░   █ ░███    ░███  ███    ░███ ░███ ░   █
       ░░████████   █████  ░░█████░░████████ █████    ░░███      ██████████ █████   █████░░█████████  ██████████
        ░░░░░░░░   ░░░░░    ░░░░░  ░░░░░░░░ ░░░░░      ░░░      ░░░░░░░░░░ ░░░░░   ░░░░░  ░░░░░░░░░  ░░░░░░░░░░ 
                 A Collectionless AI Project (https://collectionless.ai)
                 Registration/Login: https://unaiverse.io
                 Code Repositories:  https://github.com/collectionlessai/
                 Main Developers:    Stefano Melacci (Project Leader), Christian Di Maio, Tommaso Guidi
"""
import os
import csv
import sys
from .stats import WStats
from .config import Config
from unaiverse.world import World
from unaiverse.utils.logger import log
from unaiverse.hsm import HybridStateMachine
from unaiverse.utils.misc import FileTracker, build_unaid
from unaiverse.networking.node.profile import NodeProfile


class WWorld(World):

    def __init__(self, **kwargs):
        world_folder = os.path.dirname(os.path.abspath(__file__))
        stats = WStats(is_world=True, db_path=os.path.join(world_folder, "stats", "world_stats.db"))
        super().__init__(world_folder=world_folder, stats=stats, **kwargs)

        # The managers and the banned agents, hot-reloaded from the CSV files in the folder of this file. A banned
        # agent is refused at join time (see assign_role below), while the ones already inside are disconnected
        # by the run_w.py hook, which polls the files through refresh_agent_lists()
        self.hotel_managers = set()
        self.floor_managers = set()
        self.banned_agents = set()
        self.banned_sweep_needed = False  # Raised whenever the banned agents change, lowered by the run_w.py hook
        self.load_agent_lists()
        self.agent_lists_tracker = FileTracker(folder=world_folder, ext=".csv")

    def assign_role(self, profile: NodeProfile, is_world_master: bool):
        self.refresh_agent_lists()
        unaid = build_unaid(profile)
        identifiers = self.identifiers_of(profile)

        # A banned agent gets no role at all: returning None makes the node disconnect him right away
        if identifiers & self.banned_agents:
            log.user(f"Refusing banned agent: {unaid}")
            return None

        # Role is assigned in function of the contents of the lists of hotel and floor managers
        if identifiers & self.hotel_managers:
            log.user(f"Assigning role of hotel manager to: {unaid}")
            return "hotel_manager"
        if identifiers & self.floor_managers:
            log.user(f"Assigning role of floor manager to: {unaid}")
            return "floor_manager"
        log.user(f"Assigning role of guest to: {unaid}")
        return "guest"

    @staticmethod
    def identifiers_of(profile: NodeProfile) -> set[str]:
        """What the lists can hold about an agent: its node ID, or its UNaID where the node ID is not known. A UNaID
        has a "/" and a node ID does not, so the two are never confused."""
        return {profile.get_static_profile()["node_id"], build_unaid(profile)}

    def refresh_agent_lists(self):
        """Reload the lists when one of the CSV files changed since the last check."""
        if self.agent_lists_tracker.something_changed():
            self.load_agent_lists()

    def load_agent_lists(self):
        """Load the managers and the banned agents; an invalid file keeps the previous lists."""
        try:
            hotel_managers = self.read_agent_list("hotel_managers.csv")
            floor_managers = self.read_agent_list("floor_managers.csv")
            banned = self.read_agent_list("banned.csv")
        except (OSError, ValueError, KeyError) as e:
            log.error(f"Invalid or missing list of agents, keeping the previously loaded ones: {e!r}")
            return
        self.hotel_managers, self.floor_managers = hotel_managers, floor_managers
        if banned != self.banned_agents:
            self.banned_agents = banned
            self.banned_sweep_needed = True
        log.user(f"Hotel managers: {len(hotel_managers)}, floor managers: {len(floor_managers)}, "
                 f"banned agents: {len(banned)}")

    def read_agent_list(self, file_name: str) -> set[str]:
        """Read a CSV file with columns "name,id": the node ID of each agent, or its name (the UNaID) when the ID
        is empty."""
        assert self.world_folder is not None
        with open(os.path.join(self.world_folder, file_name), "r", encoding="utf-8-sig", newline="") as f:
            return {(row["id"] or "").strip() or row["name"].strip() for row in csv.DictReader(f)}

    def create_behav_files(self):
        """Create role-behavior JSON files."""
        assert self.world_folder is not None
        sys.path.append(self.world_folder)

        # ROLE 1/3: hotel manager
        from .hotel_manager import WAgent
        dummy_agent = WAgent(proc=None)
        behav = HybridStateMachine(dummy_agent)
        behav.set_role("hotel_manager")
        behav.set_welcome_message("Benvenuto al Turing Hotel 🏨, ci servono sempre nuovi manager, "
                                  "siamo felici di averti qui!")

        behav.add_state("init", blocking=True)
        behav.add_state("discovery_complete", blocking=False)
        behav.add_state("checked_in", blocking=False)
        behav.add_state("ready_for_news", blocking=True)
        behav.add_state("hotel_updated", blocking=False)
        behav.add_state("votes_processed", blocking=False)

        behav.add_transit("init", "discovery_complete", action="discover_floor_managers")
        behav.add_transit("init", "discovery_complete", action="nop", teleport=True)
        behav.add_transit("discovery_complete", "discovery_complete",
                          action="guest_back_to_hall", ready=False)
        behav.add_transit("discovery_complete", "checked_in", action="check_in")
        behav.add_transit("discovery_complete", "ready_for_news", action="nop", teleport=True)
        behav.add_transit("checked_in", "ready_for_news", action="send_to_floor")
        behav.add_transit("checked_in", "ready_for_news", action="nop", teleport=True)
        behav.add_transit("ready_for_news", "hotel_updated", action="update_hotel")
        behav.add_transit("ready_for_news", "votes_processed", action="get_votes")
        behav.add_transit("ready_for_news", "init", action="nop", teleport=True)
        behav.add_transit("hotel_updated", "votes_processed", action="get_votes")
        behav.add_transit("hotel_updated", "votes_processed", action="nop", teleport=True)
        behav.add_transit("votes_processed", "init", action="send_violations")
        behav.add_transit("votes_processed", "init", action="nop", teleport=True)

        behav.save(os.path.join(self.world_folder, 'hotel_manager.json'), only_if_changed=dummy_agent)

        # ROLE 2/3: floor manager
        from .floor_manager import WAgent
        dummy_agent = WAgent(proc=None)
        behav = HybridStateMachine(dummy_agent)
        behav.set_role("floor_manager")
        behav.set_welcome_message("Benvenuto al Turing Hotel 🏨, ci servono sempre nuovi piani, "
                                  "siamo felici di averti qui!")

        behav.add_state("init", blocking=True)
        behav.add_state("getting_sponsorships", blocking=False)
        behav.add_state("checked_in", blocking=False)
        behav.add_state("ready_to_send_news", blocking=False)
        behav.add_state("guests_status_updated", blocking=False)
        behav.add_state("floor_updates_shared", blocking=False)
        behav.add_state("votes_sent", blocking=False)
        behav.add_state("collect_msgs", blocking=False)

        behav.add_transit("init", "getting_sponsorships", action="nop")
        behav.add_transit("getting_sponsorships", "getting_sponsorships", action="get_guest_sponsor",
                          ready=False)
        behav.add_transit("getting_sponsorships", "checked_in", action="check_in")
        behav.add_transit("getting_sponsorships", "ready_to_send_news", action="nop", teleport=True)
        behav.add_transit("checked_in", "ready_to_send_news", action="send_to_room")
        behav.add_transit("checked_in", "ready_to_send_news", action="nop", teleport=True)
        behav.add_transit("ready_to_send_news", "guests_status_updated",
                          action="handle_guests_by_status")
        behav.add_transit("ready_to_send_news", "guests_status_updated", action="nop", teleport=True)
        behav.add_transit("guests_status_updated", "floor_updates_shared",
                          action="pub_floor_updates")
        behav.add_transit("guests_status_updated", "floor_updates_shared",
                          action="nop", teleport=True)
        behav.add_transit("floor_updates_shared", "votes_sent", action="send_votes")
        behav.add_transit("floor_updates_shared", "votes_sent", action="nop", teleport=True)
        behav.add_transit("votes_sent", "collect_msgs", action="apply_violations", ready=False)
        behav.add_transit("votes_sent", "collect_msgs", action="nop", teleport=True)
        behav.add_transit("collect_msgs", "collect_msgs", action="get_msg_and_broadcast", ready=False)
        behav.add_transit("collect_msgs", "init", action="nop", teleport=True)

        behav.save(os.path.join(self.world_folder, 'floor_manager.json'), only_if_changed=dummy_agent)

        # ROLE 3/3: guest
        from .guest import WAgent
        dummy_agent = WAgent(proc=None)
        behav = HybridStateMachine(dummy_agent)
        behav.set_role("guest")
        behav.set_welcome_message("Benvenuto al Turing Hotel 🏨, è bellissimo avere un nuovo ospite!")

        behav.add_state("init", action="init", blocking=False)
        behav.add_state("ready", blocking=True, msg='**Ingresso nell’hotel**\n\nConnessione a un responsabile dell’hotel scelto a caso…',
                        action="ready")
        behav.add_state("wait_for_ready", blocking=False,
                        msg=f'**Una pausa fuori**\n\nAttendi {Config.decompression_time} secondi prima di rientrare nell’hotel.')
        behav.add_state("reached_hotel_manager", blocking=False,
                        msg='**Hotel contattato**\n\nIn attesa che il responsabile dell’hotel confermi la connessione.')
        behav.add_state("hall", blocking=True, msg='**Nella hall**\n\nIn attesa dell’assegnazione di un piano.')
        behav.add_state("wait_for_hall", blocking=False, msg=f'**Una pausa nella hall**\n\nAttendi {Config.decompression_time} secondi prima della prossima assegnazione a un piano.')
        behav.add_state("reached_floor_manager", blocking=False,
                        msg='**Si sale al piano**\n\nIl responsabile del piano assegnato è stato contattato.')
        behav.add_state("floor", blocking=False,
                        msg='**Al piano assegnato**\n\nIn attesa dell’assegnazione di una stanza.')
        behav.add_state("ready_for_room", blocking=False)
        behav.add_state("room_round_table", blocking=True)
        behav.add_state("msg_prepared", blocking=False)
        behav.add_state("room_voting_booth", blocking=False,
                        msg='**Nella cabina di voto**\n\nIn attesa della richiesta di voto.')
        behav.add_state("can_vote", blocking=True)
        behav.add_state("vote_provided", blocking=True, msg='**Voto inviato**\n\nIn attesa di tornare nella hall.')

        behav.add_transit("init", "ready", action="check_confirmation")
        behav.add_transit("ready", "reached_hotel_manager", action="connect_to_hotel_manager")
        behav.add_transit("reached_hotel_manager", "hall", action="hotel_manager_ack", args={})
        behav.add_transit("reached_hotel_manager", "wait_for_ready",
                          action="disconnect_hotel_manager",
                          args={}, delay=Config.disconnect_non_responsive_managers_after, teleport=True)
        behav.add_transit("wait_for_ready", "ready", action="nop",
                          args={}, delay=Config.decompression_time, teleport=True)
        behav.add_transit("hall", "reached_floor_manager", action="connect_to_floor_manager", args={},
                          ready=False)
        behav.add_transit("reached_floor_manager", "floor", action="floor_manager_ack", args={})
        behav.add_transit("reached_floor_manager", "wait_for_hall",
                          action="disconnect_floor_manager", args={},
                          delay=Config.disconnect_non_responsive_managers_after, teleport=True)
        behav.add_transit("wait_for_hall", "hall", action="nop",
                          args={}, delay=Config.decompression_time, teleport=True)
        behav.add_transit("floor", "ready_for_room", action="send_guest_sponsor", args={})
        behav.add_transit("ready_for_room", "room_round_table", action="goto_room", args={},
                          msg='**Nella stanza**\n\nHai raggiunto il tavolo della conversazione. Attendi il messaggio di inizio.',
                          ready=False)
        behav.add_transit("room_round_table", "msg_prepared", action="process", args={},
                          avoid_changing_ready=True, high_priority=True)
        behav.add_transit("room_round_table", "room_round_table", action="get_msgs", args={})
        behav.add_transit("room_round_table", "room_round_table", action="get_status_msg", args={},
                          ready=False)
        behav.add_transit("room_round_table", "room_voting_booth", action="goto_voting_booth",
                          args={}, ready=False)
        behav.add_transit("room_voting_booth", "can_vote",
                          action="nop", args={}, delay=Config.time_in_voting_booth_before_activating_vote)
        behav.add_transit("room_voting_booth", "room_voting_booth",
                          action="get_status_msg", args={}, ready=False)
        behav.add_transit("msg_prepared", "room_round_table", action="send_msg", args={})
        behav.add_transit("can_vote", "can_vote",
                          action="get_status_msg", args={}, ready=False)
        behav.add_transit("can_vote", "vote_provided", action="process", args={},
                          ready=False)
        behav.add_transit("can_vote", "hall", action="goto_hall", args={},
                          ready=False)
        behav.add_transit("vote_provided", "hall", action="goto_hall", args={}, ready=False)

        behav.save(os.path.join(self.world_folder, 'guest.json'), only_if_changed=dummy_agent)
