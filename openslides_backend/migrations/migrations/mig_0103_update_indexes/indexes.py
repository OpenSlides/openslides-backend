from typing import Any

"""
Indexes per table that existed in the relational schema at the time this migration was created.
Each index is a dictionary consisting of index name and data needed for creating it.

3 types of indexes can be differentiated by the value in contype.
It matches the value in pg_constraint.contype for this index and defines the type of the constraint:
    - u - unique constraint
    - p - primary key
    - None - not a constraint, is a regular index
"""

schema_indexes: dict[str, dict[str, Any]] = {
    "agenda_item_t": {
        "unique_agenda_item_content_object_id_motion_id": {
            "contype": "u",
            "fields": "content_object_id_motion_id",
        },
        "unique_agenda_item_content_object_id_motion_block_id": {
            "contype": "u",
            "fields": "content_object_id_motion_block_id",
        },
        "unique_agenda_item_content_object_id_assignment_id": {
            "contype": "u",
            "fields": "content_object_id_assignment_id",
        },
        "unique_agenda_item_content_object_id_topic_id": {
            "contype": "u",
            "fields": "content_object_id_topic_id",
        },
    },
    "assignment_t": {
        "unique_assignment_sequential_number_meeting_id": {
            "contype": "u",
            "fields": "sequential_number, meeting_id",
        }
    },
    "chat_group_t": {
        "unique_chat_group_meeting_id_name": {
            "contype": "u",
            "fields": "meeting_id, name",
            "strict": False,
        }
    },
    "nm_chat_group_read_group_ids_group_t": {
        "pk_nm_chat_group_read_group_ids_group_t": {
            "contype": "p",
            "fields": "chat_group_id, group_id",
        },
        "idx_nm_chat_group_read_group_ids_group_t_chat_group_id": {
            "contype": None,
            "field": "chat_group_id",
        },
        "idx_nm_chat_group_read_group_ids_group_t_group_id": {
            "contype": None,
            "field": "group_id",
        },
    },
    "nm_chat_group_write_group_ids_group_t": {
        "pk_nm_chat_group_write_group_ids_group_t": {
            "contype": "p",
            "fields": "chat_group_id, group_id",
        },
        "idx_nm_chat_group_write_group_ids_group_t_chat_group_id": {
            "contype": None,
            "field": "chat_group_id",
        },
        "idx_nm_chat_group_write_group_ids_group_t_group_id": {
            "contype": None,
            "field": "group_id",
        },
    },
    "committee_t": {
        "unique_committee_external_id": {"contype": "u", "fields": "external_id"},
        "unique_committee_default_meeting_id": {
            "contype": "u",
            "fields": "default_meeting_id",
        },
    },
    "nm_committee_manager_ids_user_t": {
        "pk_nm_committee_manager_ids_user_t": {
            "contype": "p",
            "fields": "committee_id, user_id",
        },
        "idx_nm_committee_manager_ids_user_t_committee_id": {
            "contype": None,
            "field": "committee_id",
        },
        "idx_nm_committee_manager_ids_user_t_user_id": {
            "contype": None,
            "field": "user_id",
        },
    },
    "nm_committee_all_child_ids_committee_t": {
        "pk_nm_committee_all_child_ids_committee_t": {
            "contype": "p",
            "fields": "all_parent_id, all_child_id",
        },
        "idx_nm_committee_all_child_ids_committee_t_all_parent_id": {
            "contype": None,
            "field": "all_parent_id",
        },
        "idx_nm_committee_all_child_ids_committee_t_all_child_id": {
            "contype": None,
            "field": "all_child_id",
        },
    },
    "nm_committee_forward_to_committee_ids_committee_t": {
        "pk_nm_committee_forward_to_committee_ids_committee_t": {
            "contype": "p",
            "fields": "receive_forwardings_from_committee_id, forward_to_committee_id",
        },
        "idx_nm_committee_forward_to_committee_ids_committee_t_re9215b1e": {
            "contype": None,
            "field": "receive_forwardings_from_committee_id",
        },
        "idx_nm_committee_forward_to_committee_ids_committee_t_fo5507b60": {
            "contype": None,
            "field": "forward_to_committee_id",
        },
    },
    "gender_t": {"unique_gender_name": {"contype": "u", "fields": "name"}},
    "group_t": {
        "unique_group_meeting_id_external_id": {
            "contype": "u",
            "fields": "meeting_id, external_id",
            "strict": False,
        }
    },
    "nm_group_meeting_user_ids_meeting_user_t": {
        "pk_nm_group_meeting_user_ids_meeting_user_t": {
            "contype": "p",
            "fields": "group_id, meeting_user_id",
        },
        "idx_nm_group_meeting_user_ids_meeting_user_t_group_id": {
            "contype": None,
            "field": "group_id",
        },
        "idx_nm_group_meeting_user_ids_meeting_user_t_meeting_user_id": {
            "contype": None,
            "field": "meeting_user_id",
        },
    },
    "nm_group_mmagi_meeting_mediafile_t": {
        "pk_nm_group_mmagi_meeting_mediafile_t": {
            "contype": "p",
            "fields": "group_id, meeting_mediafile_id",
        },
        "idx_nm_group_mmagi_meeting_mediafile_t_group_id": {
            "contype": None,
            "field": "group_id",
        },
        "idx_nm_group_mmagi_meeting_mediafile_t_meeting_mediafile_id": {
            "contype": None,
            "field": "meeting_mediafile_id",
        },
    },
    "nm_group_mmiagi_meeting_mediafile_t": {
        "pk_nm_group_mmiagi_meeting_mediafile_t": {
            "contype": "p",
            "fields": "group_id, meeting_mediafile_id",
        },
        "idx_nm_group_mmiagi_meeting_mediafile_t_group_id": {
            "contype": None,
            "field": "group_id",
        },
        "idx_nm_group_mmiagi_meeting_mediafile_t_meeting_mediafile_id": {
            "contype": None,
            "field": "meeting_mediafile_id",
        },
    },
    "nm_group_read_comment_section_ids_motion_comment_section_t": {
        "pk_nm_group_read_comment_section_ids_motion_comment_section_t": {
            "contype": "p",
            "fields": "group_id, motion_comment_section_id",
        },
        "idx_nm_group_read_comment_section_ids_motion_comment_secb9c23c0": {
            "contype": None,
            "field": "group_id",
        },
        "idx_nm_group_read_comment_section_ids_motion_comment_sec520054a": {
            "contype": None,
            "field": "motion_comment_section_id",
        },
    },
    "nm_group_write_comment_section_ids_motion_comment_section_t": {
        "pk_nm_group_write_comment_section_ids_motion_comment_section_t": {
            "contype": "p",
            "fields": "group_id, motion_comment_section_id",
        },
        "idx_nm_group_write_comment_section_ids_motion_comment_sed5732f3": {
            "contype": None,
            "field": "group_id",
        },
        "idx_nm_group_write_comment_section_ids_motion_comment_se3ab0450": {
            "contype": None,
            "field": "motion_comment_section_id",
        },
    },
    "nm_group_poll_ids_poll_t": {
        "pk_nm_group_poll_ids_poll_t": {"contype": "p", "fields": "group_id, poll_id"},
        "idx_nm_group_poll_ids_poll_t_group_id": {"contype": None, "field": "group_id"},
        "idx_nm_group_poll_ids_poll_t_poll_id": {"contype": None, "field": "poll_id"},
    },
    "list_of_speakers_t": {
        "unique_list_of_speakers_sequential_number_meeting_id": {
            "contype": "u",
            "fields": "sequential_number, meeting_id",
        },
        "unique_list_of_speakers_content_object_id_motion_id": {
            "contype": "u",
            "fields": "content_object_id_motion_id",
        },
        "unique_list_of_speakers_content_object_id_motion_block_id": {
            "contype": "u",
            "fields": "content_object_id_motion_block_id",
        },
        "unique_list_of_speakers_content_object_id_assignment_id": {
            "contype": "u",
            "fields": "content_object_id_assignment_id",
        },
        "unique_list_of_speakers_content_object_id_topic_id": {
            "contype": "u",
            "fields": "content_object_id_topic_id",
        },
        "unique_list_of_speakers_content_object_id_meeting_mediafile_id": {
            "contype": "u",
            "fields": "content_object_id_meeting_mediafile_id",
        },
    },
    "mediafile_t": {
        "unique_mediafile_title_parent_id_owner_id": {
            "contype": "u",
            "fields": "title, parent_id, owner_id",
            "strict": True,
        },
        "unique_mediafile_token": {"contype": "u", "fields": "token"},
    },
    "meeting_t": {
        "unique_meeting_external_id": {"contype": "u", "fields": "external_id"},
        "unique_meeting_motions_default_workflow_id": {
            "contype": "u",
            "fields": "motions_default_workflow_id",
        },
        "unique_meeting_motions_default_amendment_workflow_id": {
            "contype": "u",
            "fields": "motions_default_amendment_workflow_id",
        },
        "unique_meeting_logo_projector_main_id": {
            "contype": "u",
            "fields": "logo_projector_main_id",
        },
        "unique_meeting_logo_projector_header_id": {
            "contype": "u",
            "fields": "logo_projector_header_id",
        },
        "unique_meeting_logo_web_header_id": {
            "contype": "u",
            "fields": "logo_web_header_id",
        },
        "unique_meeting_logo_pdf_header_l_id": {
            "contype": "u",
            "fields": "logo_pdf_header_l_id",
        },
        "unique_meeting_logo_pdf_header_r_id": {
            "contype": "u",
            "fields": "logo_pdf_header_r_id",
        },
        "unique_meeting_logo_pdf_footer_l_id": {
            "contype": "u",
            "fields": "logo_pdf_footer_l_id",
        },
        "unique_meeting_logo_pdf_footer_r_id": {
            "contype": "u",
            "fields": "logo_pdf_footer_r_id",
        },
        "unique_meeting_logo_pdf_ballot_paper_id": {
            "contype": "u",
            "fields": "logo_pdf_ballot_paper_id",
        },
        "unique_meeting_font_regular_id": {"contype": "u", "fields": "font_regular_id"},
        "unique_meeting_font_italic_id": {"contype": "u", "fields": "font_italic_id"},
        "unique_meeting_font_bold_id": {"contype": "u", "fields": "font_bold_id"},
        "unique_meeting_font_bold_italic_id": {
            "contype": "u",
            "fields": "font_bold_italic_id",
        },
        "unique_meeting_font_monospace_id": {
            "contype": "u",
            "fields": "font_monospace_id",
        },
        "unique_meeting_font_chyron_speaker_name_id": {
            "contype": "u",
            "fields": "font_chyron_speaker_name_id",
        },
        "unique_meeting_font_projector_h1_id": {
            "contype": "u",
            "fields": "font_projector_h1_id",
        },
        "unique_meeting_font_projector_h2_id": {
            "contype": "u",
            "fields": "font_projector_h2_id",
        },
        "unique_meeting_reference_projector_id": {
            "contype": "u",
            "fields": "reference_projector_id",
        },
        "unique_meeting_list_of_speakers_countdown_id": {
            "contype": "u",
            "fields": "list_of_speakers_countdown_id",
        },
        "unique_meeting_poll_countdown_id": {
            "contype": "u",
            "fields": "poll_countdown_id",
        },
        "unique_meeting_default_group_id": {
            "contype": "u",
            "fields": "default_group_id",
        },
        "unique_meeting_admin_group_id": {"contype": "u", "fields": "admin_group_id"},
        "unique_meeting_anonymous_group_id": {
            "contype": "u",
            "fields": "anonymous_group_id",
        },
    },
    "nm_meeting_present_user_ids_user_t": {
        "pk_nm_meeting_present_user_ids_user_t": {
            "contype": "p",
            "fields": "meeting_id, user_id",
        },
        "idx_nm_meeting_present_user_ids_user_t_meeting_id": {
            "contype": None,
            "field": "meeting_id",
        },
        "idx_nm_meeting_present_user_ids_user_t_user_id": {
            "contype": None,
            "field": "user_id",
        },
    },
    "meeting_mediafile_t": {
        "unique_meeting_mediafile_mediafile_id_meeting_id": {
            "contype": "u",
            "fields": "mediafile_id, meeting_id",
            "strict": False,
        }
    },
    "gm_meeting_mediafile_attachment_ids_t": {
        "unique_meeting_mediafile_id_attachment_id": {
            "contype": "u",
            "fields": "meeting_mediafile_id, attachment_id",
        },
        "idx_gm_meeting_mediafile_attachment_ids_t_meeting_mediafile_id": {
            "contype": None,
            "field": "meeting_mediafile_id",
        },
        "idx_gm_meeting_mediafile_attachment_ids_t_attachment_id": {
            "contype": None,
            "field": "attachment_id",
        },
        "idx_gm_meeting_mediafile_attachment_ids_t_attachment_id_3c67b77": {
            "contype": None,
            "field": "attachment_id_motion_id",
        },
        "idx_gm_meeting_mediafile_attachment_ids_t_attachment_id_8abf47a": {
            "contype": None,
            "field": "attachment_id_topic_id",
        },
        "idx_gm_meeting_mediafile_attachment_ids_t_attachment_id_66fb18e": {
            "contype": None,
            "field": "attachment_id_assignment_id",
        },
    },
    "meeting_user_t": {
        "unique_meeting_user_meeting_id_user_id": {
            "contype": "u",
            "fields": "meeting_id, user_id",
            "strict": False,
        }
    },
    "nm_meeting_user_structure_level_ids_structure_level_t": {
        "pk_nm_meeting_user_structure_level_ids_structure_level_t": {
            "contype": "p",
            "fields": "meeting_user_id, structure_level_id",
        },
        "idx_nm_meeting_user_structure_level_ids_structure_level_a842d49": {
            "contype": None,
            "field": "meeting_user_id",
        },
        "idx_nm_meeting_user_structure_level_ids_structure_level_abd5dca": {
            "contype": None,
            "field": "structure_level_id",
        },
    },
    "motion_t": {
        "unique_motion_meeting_id_number": {
            "contype": "u",
            "fields": "meeting_id, number",
            "strict": False,
        },
        "unique_motion_sequential_number_meeting_id": {
            "contype": "u",
            "fields": "sequential_number, meeting_id",
        },
    },
    "nm_motion_all_derived_motion_ids_motion_t": {
        "pk_nm_motion_all_derived_motion_ids_motion_t": {
            "contype": "p",
            "fields": "all_origin_id, all_derived_motion_id",
        },
        "idx_nm_motion_all_derived_motion_ids_motion_t_all_origin_id": {
            "contype": None,
            "field": "all_origin_id",
        },
        "idx_nm_motion_all_derived_motion_ids_motion_t_all_derivee757fda": {
            "contype": None,
            "field": "all_derived_motion_id",
        },
    },
    "nm_motion_identical_motion_ids_motion_t": {
        "pk_nm_motion_identical_motion_ids_motion_t": {
            "contype": "p",
            "fields": "identical_motion_id_1, identical_motion_id_2",
        },
        "idx_nm_motion_identical_motion_ids_motion_t_identical_mo6988270": {
            "contype": None,
            "field": "identical_motion_id_1",
        },
        "idx_nm_motion_identical_motion_ids_motion_t_identical_moe0b67bf": {
            "contype": None,
            "field": "identical_motion_id_2",
        },
    },
    "gm_motion_state_extension_reference_ids_t": {
        "unique_motion_id_state_extension_reference_id": {
            "contype": "u",
            "fields": "motion_id, state_extension_reference_id",
        },
        "idx_gm_motion_state_extension_reference_ids_t_motion_id": {
            "contype": None,
            "field": "motion_id",
        },
        "idx_gm_motion_state_extension_reference_ids_t_state_exte869c61b": {
            "contype": None,
            "field": "state_extension_reference_id",
        },
        "idx_gm_motion_state_extension_reference_ids_t_state_extee77cee3": {
            "contype": None,
            "field": "state_extension_reference_id_motion_id",
        },
    },
    "gm_motion_recommendation_extension_reference_ids_t": {
        "unique_motion_id_recommendation_extension_reference_id": {
            "contype": "u",
            "fields": "motion_id, recommendation_extension_reference_id",
        },
        "idx_gm_motion_recommendation_extension_reference_ids_t_m81631d0": {
            "contype": None,
            "field": "motion_id",
        },
        "idx_gm_motion_recommendation_extension_reference_ids_t_r6488b59": {
            "contype": None,
            "field": "recommendation_extension_reference_id",
        },
        "idx_gm_motion_recommendation_extension_reference_ids_t_r1489537": {
            "contype": None,
            "field": "recommendation_extension_reference_id_motion_id",
        },
    },
    "motion_block_t": {
        "unique_motion_block_sequential_number_meeting_id": {
            "contype": "u",
            "fields": "sequential_number, meeting_id",
        }
    },
    "motion_category_t": {
        "unique_motion_category_sequential_number_meeting_id": {
            "contype": "u",
            "fields": "sequential_number, meeting_id",
        }
    },
    "motion_comment_t": {
        "unique_motion_comment_motion_id_section_id": {
            "contype": "u",
            "fields": "motion_id, section_id",
            "strict": False,
        }
    },
    "motion_comment_section_t": {
        "unique_motion_comment_section_sequential_number_meeting_id": {
            "contype": "u",
            "fields": "sequential_number, meeting_id",
        }
    },
    "motion_editor_t": {
        "unique_motion_editor_meeting_user_id_motion_id": {
            "contype": "u",
            "fields": "meeting_user_id, motion_id",
            "strict": False,
        }
    },
    "motion_state_t": {
        "unique_motion_state_name_workflow_id": {
            "contype": "u",
            "fields": "name, workflow_id",
            "strict": False,
        }
    },
    "nm_motion_state_next_state_ids_motion_state_t": {
        "pk_nm_motion_state_next_state_ids_motion_state_t": {
            "contype": "p",
            "fields": "previous_state_id, next_state_id",
        },
        "idx_nm_motion_state_next_state_ids_motion_state_t_previoa964ca1": {
            "contype": None,
            "field": "previous_state_id",
        },
        "idx_nm_motion_state_next_state_ids_motion_state_t_next_state_id": {
            "contype": None,
            "field": "next_state_id",
        },
    },
    "motion_submitter_t": {
        "unique_motion_submitter_meeting_user_id_motion_id": {
            "contype": "u",
            "fields": "meeting_user_id, motion_id",
            "strict": False,
        }
    },
    "motion_supporter_t": {
        "unique_motion_supporter_meeting_user_id_motion_id": {
            "contype": "u",
            "fields": "meeting_user_id, motion_id",
            "strict": False,
        }
    },
    "motion_workflow_t": {
        "unique_motion_workflow_sequential_number_meeting_id": {
            "contype": "u",
            "fields": "sequential_number, meeting_id",
        },
        "unique_motion_workflow_first_state_id": {
            "contype": "u",
            "fields": "first_state_id",
        },
    },
    "motion_working_group_speaker_t": {
        "unique_motion_working_group_speaker_meeting_user_id_motion_id": {
            "contype": "u",
            "fields": "meeting_user_id, motion_id",
            "strict": False,
        }
    },
    "option_t": {
        "unique_option_content_object_id_poll_id": {
            "contype": "u",
            "fields": "content_object_id, poll_id",
            "strict": False,
        },
        "unique_option_content_object_id_poll_candidate_list_id": {
            "contype": "u",
            "fields": "content_object_id_poll_candidate_list_id",
        },
    },
    "organization_t": {
        "unique_organization_theme_id": {"contype": "u", "fields": "theme_id"}
    },
    "gm_organization_tag_tagged_ids_t": {
        "unique_organization_tag_id_tagged_id": {
            "contype": "u",
            "fields": "organization_tag_id, tagged_id",
        },
        "idx_gm_organization_tag_tagged_ids_t_organization_tag_id": {
            "contype": None,
            "field": "organization_tag_id",
        },
        "idx_gm_organization_tag_tagged_ids_t_tagged_id": {
            "contype": None,
            "field": "tagged_id",
        },
        "idx_gm_organization_tag_tagged_ids_t_tagged_id_committee_id": {
            "contype": None,
            "field": "tagged_id_committee_id",
        },
        "idx_gm_organization_tag_tagged_ids_t_tagged_id_meeting_id": {
            "contype": None,
            "field": "tagged_id_meeting_id",
        },
    },
    "personal_note_t": {
        "unique_personal_note_meeting_user_id_content_object_id": {
            "contype": "u",
            "fields": "meeting_user_id, content_object_id",
            "strict": False,
        }
    },
    "poll_t": {
        "unique_poll_sequential_number_meeting_id": {
            "contype": "u",
            "fields": "sequential_number, meeting_id",
        },
        "unique_poll_global_option_id": {"contype": "u", "fields": "global_option_id"},
    },
    "nm_poll_voted_ids_user_t": {
        "pk_nm_poll_voted_ids_user_t": {"contype": "p", "fields": "poll_id, user_id"},
        "idx_nm_poll_voted_ids_user_t_poll_id": {"contype": None, "field": "poll_id"},
        "idx_nm_poll_voted_ids_user_t_user_id": {"contype": None, "field": "user_id"},
    },
    "projector_t": {
        "unique_projector_sequential_number_meeting_id": {
            "contype": "u",
            "fields": "sequential_number, meeting_id",
        }
    },
    "projector_countdown_t": {
        "unique_projector_countdown_meeting_id_title": {
            "contype": "u",
            "fields": "meeting_id, title",
            "strict": False,
        }
    },
    "structure_level_t": {
        "unique_structure_level_meeting_id_name": {
            "contype": "u",
            "fields": "meeting_id, name",
            "strict": False,
        }
    },
    "structure_level_list_of_speakers_t": {
        "unique_structure_level_list_of_speakers_meeting_id_struce047abe": {
            "contype": "u",
            "fields": "meeting_id, structure_level_id, list_of_speakers_id",
            "strict": False,
        }
    },
    "gm_tag_tagged_ids_t": {
        "unique_tag_id_tagged_id": {"contype": "u", "fields": "tag_id, tagged_id"},
        "idx_gm_tag_tagged_ids_t_tag_id": {"contype": None, "field": "tag_id"},
        "idx_gm_tag_tagged_ids_t_tagged_id": {"contype": None, "field": "tagged_id"},
        "idx_gm_tag_tagged_ids_t_tagged_id_agenda_item_id": {
            "contype": None,
            "field": "tagged_id_agenda_item_id",
        },
        "idx_gm_tag_tagged_ids_t_tagged_id_assignment_id": {
            "contype": None,
            "field": "tagged_id_assignment_id",
        },
        "idx_gm_tag_tagged_ids_t_tagged_id_motion_id": {
            "contype": None,
            "field": "tagged_id_motion_id",
        },
    },
    "topic_t": {
        "unique_topic_sequential_number_meeting_id": {
            "contype": "u",
            "fields": "sequential_number, meeting_id",
        }
    },
    "user_t": {
        "unique_user_username": {"contype": "u", "fields": "username"},
        "unique_user_member_number": {"contype": "u", "fields": "member_number"},
        "unique_user_saml_id": {"contype": "u", "fields": "saml_id"},
    },
}
