 
import os
import subprocess
import json
import shutil
import n4d.responses
import configparser
import html
from pathlib import Path

class EasySitesManager:

	DELETE_SITE_ERROR = -1
	SYNC_CONTENT_ERROR = -2
	RENAME_SITE_OLD_NOT_EXISTS_ERROR = -3
	RENAME_SITE_PROBLEMS_ERROR = -4
	CREATE_SITE_ICON_ERROR = -5
	CREATE_SYMLINK_FOLDER_ERROR = -6
	READING_CONFIGURATION_FILE_ERROR = -7
	SAVING_SITE_ERROR = -8
	EDIT_SITE_ERROR = -9
	ALL_SITES_REMOVED_ERROR = -10
	ALL_SITE_SHOW_ERROR = -11
	ALL_SITE_HIDE_ERROR = -12
	MOUNT_CONTENT_ERROR = -13
	UNMOUNT_CONTENT_ERROR = -14
	AUTOMOUNT_ENABLE_ERROR = -15
	AUTOMOUNT_DISABLE_ERROR = -16
	SHOW_SITE_ERROR = -17
	HIDE_SITE_ERROR = -18

	ALL_SUCCESSFULL_CODE = 0
	EDIT_SITE_SUCCESSFUL = 1
	SITE_CREATED_SUCCESSFUL = 2
	DELETE_SITE_SUCCESSFUL = 3
	ALL_SITES_REMOVED_SUCCESSFUL = 4
	ALL_SITES_SHOW_SUCCESSFUL = 5
	ALL_SITES_HIDE_SUCCESSFUL = 6
	SYNC_CONTENT_SUCCESSFULL = 7
	MOUNT_CONTENT_SUCCESSFULL = 8
	UNMOUNT_CONTENT_SUCCESSFULL = 9
	AUTOMOUNT_ENABLE_SUCCESSFULL = 10
	AUTOMOUNT_DISABLE_SUCCESSFULL = 11
	SHOW_SITE_SUCCESSFULL = 12
	HIDE_SITE_SUCCESSFULL = 13

	def __init__(self):

		self.config_dir = Path("/etc/easysites/")
		self.net_folder = Path("/net/server-sync/easy-sites")
		self.var_folder = Path("/var/www/easy-sites/")
		self.icons_path = Path("/var/www/easy-sites/icons")
		self.sites_html = Path("/var/www/easy-sites/sites.html")
		self.systemd_dest = Path("/etc/systemd/system")
		self.templates_folder = Path("/usr/share/lliurex-easy-sites/templates")
		self.sites_template = self.templates_folder / "sites_template.html"
		self.systemdUnit_template = self.templates_folder / "systemd_mount.template"
		self.index_mount_template = self.templates_folder / "index_mount_template.html"
		self.sites_config = {}
		
	def read_conf(self):
		
		count_errors = 0
		self._create_dirs()	
		
		if not self.config_dir.is_dir():
			self._create_conf()
	
		self.sites_config={}

		for item in self.config_dir.iterdir():
			if not item.is_file():
				continue

			try:
				with item.open('r',encoding="utf-8") as fd:
					data = json.load(fd)

				if "id" in data and "mountUnit" in data:
					self.sites_config[data["id"]] = data

			except (json.JSONDecodeError, OSError, TypeError):
				count_errors += 1				

		if count_errors == 0:
			result = {
				"status": True,
				"msg": "Configurations files readed successfuly",
				"code": EasySitesManager.ALL_SUCCESSFULL_CODE,
				"data": self.sites_config
			}
		else:				
			result = {
				"status": False,
				"msg": "",
				"code": EasySitesManager.READING_CONFIGURATION_FILE_ERROR,
				"data": self.sites_config
			}				

		return n4d.responses.build_successful_call_response(result)	

	#def read_conf	
	
	def write_conf(self,info):

		try:
			new_file = f"easy-{info['id']}.json"		
			new_path = self.config_dir / new_file

			with new_path.open("w",encoding="utf-8") as fd:
				json.dump(info,fd,ensure_ascii=False,indent=4)
		
			self.sites_config[info["id"]] = info
			status = True
			msg = "Site config saved successfully"
			code = EasySitesManager.EDIT_SITE_SUCCESSFUL

		except Exception as e:
			status = False
			msg = "Unabled to saved site config: "+str(e)
			code = EasySitesManager.SAVING_SITE_ERROR

		result = {"status": status, "msg": msg, "code": code}
		return n4d.responses.build_successful_call_response(result)			

	#def _write_conf	

	def create_new_site(self,info,pixbuf_path):

		site_id = info["id"]
		systemd_unit = info["systemdUnit"]

		try:
			for step in (
				lambda: self._create_new_site_folder(site_id, info["mountUnit"]),
				lambda: self._create_site_icon(site_id,pixbuf_path),
				lambda: self._create_symlink_folder(site_id)
			):
				result = step()
				if not result["status"]:
					self.delete_site(site_id,systemd_unit)
					return self._build_create_response(False,result["code"])

			if info["mountUnit"]:
				result = self._mount_site_content(
								info["sync_folder"],
								info["site_folder"],
								info["systemdUnit"],
								info["auto_mount"]
							)
			else:
				result = self._sync_site_content(info["sync_folder"],info["site_folder"])

			if not result["status"]:
				self.delete_site(site_id,systemd_unit)
				return self._build_create_response(False,result["code"])

			result = self.write_conf(info).get('return',None) or {"status": False, "code": EasySitesManager.SAVING_SITE_ERROR}

			if not result["status"]:
				self.delete_site(site_id, systemd_unit)
				return self._build_create_response(False,result["code"])

			result["code"] = EasySitesManager.SITE_CREATED_SUCCESSFUL
			self._create_sites_html()
			return self._build_create_response(True,result["code"])

		finally:
			self._remove_tmp_site_backup(pixbuf_path)
			self._clean_folder()
			
	#def create_new_site
	
	def edit_site(self,info,pixbuf_path,orig_id,required_sync=False):

		orig_config = self.sites_config.get(orig_id)

		result = {
			"status": False,
			"msg": "",
			"code": EasySitesManager.EDIT_SITE_ERROR,
			"data": ""
		}

		if not orig_config:
			result["msg"] = f"Original site config not found: {orig_id}"
			return n4d.responses.build_successful_call_response(result)

		actions_todo = self._get_actions_todo(info,orig_id,required_sync,pixbuf_path)
		result_backup = self._make_tmp_site_backup(orig_id)

		if not result_backup.get('status'):
			self._remove_tmp_site_backup(None, True)
			self._clean_folder()
			return n4d.responses.build_successful_call_response(result)

		orig_systemd_unit = orig_config.get("systemdUnit")
		is_mount_active = self._get_systemdUnit_status(orig_systemd_unit) if orig_systemd_unit else False

		icon_changed = False
		rename_changed = False
		sync_changed = False

		try:
			if "rename" in actions_todo:
				result_rename = self._rename_site(info,pixbuf_path,orig_id,required_sync)
				if not result_rename.get("status"):
					raise RuntimeError(result_rename)

				rename_changed = True
			else:
				if 'sync_content' in actions_todo:
					if info.get("mountUnit"):
						result_sync = self._mount_site_content(
											info["sync_folder"],
											info["site_folder"],
											info["systemdUnit"],
											info["auto_mount"],
											is_mount_active
										)
					else:
						result_sync = self._sync_site_content(info["sync_folder"],info["site_folder"])	
					
					if not result_sync.get("status"):
						raise RuntimeError(result_sync)

					sync_changed = True
				
				if 'manage_auto_mount' in actions_todo:
					result_auto_mount = self.manage_auto_mount(info["systemdUnit"],info["auto_mount"]).get('return')
					if not result_auto_mount.get("status"):
						raise RuntimeError(result_auto_mount)
					
				if 'icon' in actions_todo:
					result_icon = self._create_site_icon(info["id"],pixbuf_path,orig_id)
					if not result_icon.get("status"):
						raise RuntimeError(result_icon)

					icon_changed = True

			if 'visibility' in actions_todo:
				result_save = self.change_site_visibility(info,create_html=False).get('return')
				success_code = result_save.get("code")
			else:
				result_save = self.write_conf(info).get('return')
				success_code = EasySitesManager.EDIT_SITE_SUCCESSFUL

			if not result_save.get("status"):
				raise RuntimeError(result_save)

			result = {
				"status": True,
				"msg": "",
				"code": success_code,
				"data": ""
			}

		except RuntimeError as err:
			if rename_changed or icon_changed or sync_changed:
				self._undo_edit_changes(
						orig_id,info["id"],
						rename_changed,
						icon_changed,
						info.get("systemdUnit"),
						is_mount_active
					)

			if err.args and isinstance(err.args[0],dict):
				result = err.args[0]

		finally:
			self._remove_tmp_site_backup(pixbuf_path, True)

		if result.get("status"):
			self._create_sites_html()

		self._clean_folder()

		return n4d.responses.build_successful_call_response(result)

	#def edit_site		

	def delete_site(self,site_id,systemd_unit,create_html=True):
	
		try:
			if systemd_unit:
				ret = self._delete_systemd_unit(systemd_unit)
				if not ret.get("status"):
					ret["code"]: EasySitesManager.DELETE_SITE_ERROR
					return n4d.responses.build_successful_call_response(ret)

			site_prefix = f"easy-{site_id}"
			icon_path = self.icons_path / f"{site_prefix}.png"
			icon_path.unlink(missing_ok=True)

			symlink_path = self.var_folder / site_prefix

			if symlink_path.is_symlink() or symlink_path.is_file():
				symlink_path.unlink(missing_ok=True)

			site_folder_path = self.net_folder / site_prefix

			if site_folder_path.is_dir():
				shutil.rmtree(site_folder_path)

			self._clean_folder()
			return self._delete_site_conf(site_id,create_html)

		except Exception as e:
			print(str(e))
			result = {
				"status": False,
				"msg": str(e),
				"code": EasySitesManager.DELETE_SITE_ERROR,
				"data": ""
			}
			
			return n4d.responses.build_successful_call_response(result)

	#def delete_site	

	def change_site_visibility(self,info, create_html=True):

		is_visible = info.get("visibility")
		code_ok = EasySitesManager.SHOW_SITE_SUCCESSFULL if is_visible else EasySitesManager.HIDE_SITE_SUCCESSFULL
		code_error = EasySitesManager.SHOW_SITE_ERROR if is_visible else EasySitesManager.HIDE_SITE_ERROR

		result = self.write_conf(info).get('return')

		if result.get("status"):
			result["code"] = code_ok
			if create_html:
				self._create_sites_html()
		else:
			result["code"] = code_error

		return n4d.responses.build_successful_call_response(result)
	
	#def change_site_visibility

	def delete_all_sites(self):

		count_errors = 0

		sites_to_delete = list(self.sites_config.values())

		for site in sites_to_delete:
			site_id = site.get("id")
			systemd_unit = site.get("systemdUnit")
			ret = self.delete_site(site_id,systemd_unit,False).get("return")

			if not ret.get("status"):
				count_errors += 1

		if count_errors == 0:
			result = {
				"status": True,
				"msg": "All sites removed successfully",
				"code": EasySitesManager.ALL_SITES_REMOVED_SUCCESSFUL,
				"data": ""
			}
		else:
			result = {
				"status": False,
				"msg": "All sites removed with errors",
				"code": EasySitesManager.ALL_SITES_REMOVED_ERROR,
				"data": ""
			}
		
		self._create_sites_html()

		return n4d.responses.build_successful_call_response(result)

	#def delete_all_sites

	def change_all_sites_visibility(self,visible):

		count_errors = 0
		is_visible = visible

		sites_to_change = list(self.sites_config.values())

		for site in sites_to_change:

			if site.get("visibility") == is_visible:
				continue

			updated_info = site.copy()
			updated_info["visibility"] = is_visible

			result_write = self.write_conf(updated_info).get("return")
			if result_write.get("status"):
				site["visibility"] = is_visible

			else:
				count_errors += 1

		if count_errors == 0:
			msg_code = EasySitesManager.ALL_SITES_SHOW_SUCCESSFUL if is_visible else EasySitesManager.ALL_SITES_HIDE_SUCCESSFUL
			result = {
				"status": True,
				"msg": "Changed visibilty of all sites",
				"code": msg_code,
				"data": ""
			}
		else:
			msg_code = EasySitesManager.ALL_SITE_SHOW_ERROR if is_visible else EasySitesManager.ALL_SITE_HIDE_ERROR
			result = {
				"status": False,
				"msg": "Changed visibilty of all sites with errors",
				"code": msg_code,
				"data": ""
			}
	
		self._create_sites_html()
		return n4d.responses.build_successful_call_response(result)

	#def change_all_sites_visibility

	def sync_content(self,site_id,sync_from):

		site_info = self.sites_config.get(site_id)

		if not site_info:
			result = {
				"status": False,
				"msg": f"Site configuration not found for id: {site_id}",
				"code": EasySitesManager.SYNC_CONTENT_ERROR,
				"data": ""
			}

			return n4d.responses.build_successful_call_response(result)

		old_sync_folder = site_info.get("sync_folder")

		if site_info.get("mountUnit"):
			result = self._mount_site_content(
							sync_from,
							site_info["site_folder"],
							site_info["systemdUnit"],
							site_info["auto_mount"]
						)
		else:
			result = self._sync_site_content(sync_from,site_info["site_folder"])

		if result.get("status") and sync_from != site_info.get("sync_folder"):
			updated_info = site_info.copy()
			updated_info["sync_folder"] = sync_from
			
			result_write = self.write_conf(updated_info).get("return")
			if not result_write.get("status"):
				if site_info.get("mountUnit") and old_sync_folder:
					self._mount_site_content(
							old_sync_folder,
							site_info["site_folder"],
							site_info["systemdUnit"],
							site_info["auto_mount"]
						)					
			
				result = result_write

		return n4d.responses.build_successful_call_response(result)

	#def sync_content

	def manage_systemd_status(self,systemd_unit,action):

		codes = {
			"start": (EasySitesManager.MOUNT_CONTENT_SUCCESSFULL, EasySitesManager.MOUNT_CONTENT_ERROR),
			"stop": (EasySitesManager.UNMOUNT_CONTENT_SUCCESSFULL, EasySitesManager.UNMOUNT_CONTENT_ERROR)
		}

		return self._run_systemctl_action(systemd_unit,action,codes)

	#def manage_systemd_status

	def manage_auto_mount(self,systemd_unit,auto_mount):

		codes = {
			"enable": (EasySitesManager.AUTOMOUNT_ENABLE_SUCCESSFULL, EasySitesManager.AUTOMOUNT_ENABLE_ERROR),
			"disable": (EasySitesManager.AUTOMOUNT_DISABLE_SUCCESSFULL, EasySitesManager.AUTOMOUNT_DISABLE_ERROR)
		}

		return self._run_systemctl_action(systemd_unit,auto_mount,codes)
	
	#def manage_auto_mount

	def _create_dirs(self):

		if not self.net_folder.is_dir():
			self.net_folder.mkdir(parents=True, exist_ok=True)
			self._fix_folder_perm()

	#def _create_dirs			
	
	def _create_conf(self):

		self.config_dir.mkdir(parents=True,exist_ok=True)

		return {"status":True,"msg":"Configuration folder created successfuly","code":"","data":""}

	#def create_conf

	def _delete_site_conf(self,site_id,create_html=True):

		conf_file = f"easy-{site_id}.json"		
		conf_file_path = self.config_dir / conf_file	

		try:
			conf_file_path.unlink(missing_ok=True)
			self.sites_config.pop(site_id,None)
			status = True
			msg = "Conf site delete successfully"
			code = EasySitesManager.DELETE_SITE_SUCCESSFUL	

			if create_html:
				self._create_sites_html()

		except Exception as e:
			status = False
			msg = f"Unabled to delete site config: {e}"
			code = EasySitesManager.DELETE_SITE_ERROR

		result = {"status": status, "msg": msg, "code": code}

		return n4d.responses.build_successful_call_response(result)	
	
	#def _delete_site_conf

	def _create_new_site_folder(self,site_id,mount_unit):

		try:
			new_site = f"easy-{site_id}"
			new_site_path = self.net_folder / new_site

			new_site_path.mkdir(parents=True,exist_ok=True)

			if mount_unit:
				shutil.copy2(self.index_mount_template, new_site_path / "index.html")

			return {
				"status": True, 
				"msg": "Site folder create successfully", 
				"code": "", 
				"data": ""
			}
								
		except Exception as e:
			return {
				"status": False,
				"msg": str(e),
				"code":EasySitesManager.SYNC_CONTENT_ERROR,
				"data":""
			}

	#_create_new_site_folder		

	def _rename_site(self,info,pixbuf_path,orig_id,required_sync):

		new_id = info["id"]
		orig_config = self.sites_config.get(orig_id)
		orig_systemd_unit = orig_config.get("systemdUnit")
		is_mount_active = False

		if orig_systemd_unit is not None:
			is_mount_active = self._get_systemdUnit_status(orig_systemd_unit)
			result_unmount = self._delete_systemd_unit(orig_systemd_unit)

			if not result_unmount["status"]:
				return result_unmount
		
		result_rename_folder = self._rename_site_folder(new_id,orig_id)
		if not result_rename_folder["status"]:
			if orig_systemd_unit is not None:
				self._mount_site_content(
						orig_config["sync_folder"],
						orig_config["site_folder"],
						orig_systemd_unit,
						orig_config["auto_mount"],
						is_mount_active
					)

			return result_rename_folder

		icon_source = pixbuf_path if pixbuf_path is not None else (self.icons_path / f"easy-{orig_id}.png")

		steps = [
			lambda: self._create_site_icon(new_id,icon_source,orig_id),
			lambda: self._create_symlink_folder(new_id,orig_id)
		]

		if info["mountUnit"]:
			steps.append(
				lambda: self._mount_site_content(
								info["sync_folder"],
								info["site_folder"],
								info["systemdUnit"],
								info["auto_mount"],
								is_mount_active
							)
			)
		elif required_sync:
			steps.append(
				lambda: self._sync_site_content(info["sync_folder"],info["site_folder"])
			)

		for step in steps:
			result = step()
			if not result["status"]:
				self._undo_edit_changes(orig_id,new_id,True,True,info["systemdUnit"],is_mount_active)
				return result

		result_del_conf = self._delete_site_conf(orig_id,create_html=False).get('return')

		if not result_del_conf.get("status"):
			self._undo_edit_changes(orig_id,new_id,True,True,info["systemdUnit"],is_mount_active)
			
		return result_del_conf
					
	#def_rename_site

	def _rename_site_folder(self,site_id,orig_id):

		orig_site = self.net_folder / f"easy-{orig_id}"
		new_site = self.net_folder / f"easy-{site_id}"

		try:
			if not orig_site.is_dir():
				return {
					"status": False,
					"msg": "",
					"code": EasySitesManager.RENAME_SITE_OLD_NOT_EXISTS_ERROR,
					"data": ""
				}
			orig_site.rename(new_site)
			return {
				"status": True,
				"msg": "Site rename successfully",
				"code": "",
				"data": ""
			}
		
		except Exception as e:
			return {
				"status": False,
				"msg": str(e),
				"code": EasySitesManager.RENAME_SITE_PROBLEMS_ERROR,
				"data":""
			}

	#def_rename_site_folder

	def _create_site_icon(self,site_id,pixbuf_path,orig_id=None):

		try:
			new_icon_path = self.icons_path / f"easy-{site_id}.png"
			src_icon = Path(pixbuf_path)

			if src_icon.resolve() != new_icon_path.resolve():
				shutil.copy2(src_icon,new_icon_path)

			if orig_id is not None and site_id != orig_id:
				old_icon_path = self.icons_path / f"easy-{orig_id}.png"
				old_icon_path.unlink(missing_ok=True)

			return {
				"status": True,
				"msg": "icon site create successfully",
				"code": "",
				"data": "" 
			}
		except Exception as e:
			return {
				"status": False,
				"msg": str(e),
				"code": EasySitesManager.CREATE_SITE_ICON_ERROR,
				"data": ""
			}

	#def create_site_icon	

	def _create_symlink_folder(self,site_id,orig_id=None):

		try:
			if site_id != orig_id:
				new_symlink = f"easy-{site_id}"	
				new_symlink_path = self.var_folder / new_symlink
				source_symlink_path = self.net_folder / new_symlink

				new_symlink_path.symlink_to(source_symlink_path,target_is_directory=True)

				if orig_id is not None:
					old_symlink_path = self.var_folder / f"easy-{orig_id}"
					old_symlink_path.unlink(missing_ok=True)

				return {
					"status": True,
					"msg": "link to /net create successfully",
					"code": "",
					"data": ""
				}

		except Exception as e:
			return {
				"status": False,
				"msg": str(e),
				"code": EasySitesManager.CREATE_SYMLINK_FOLDER_ERROR,
				"data": ""
			}
		
	#def _create_symlink_folder

	def _make_tmp_site_backup(self,orig_id):

		self.backup_path = Path("/tmp") / f"easy-site-{orig_id}"
		self.backup_path_config = self.backup_path / "config"

		try:
			self.backup_path_config.mkdir(parents=True, exist_ok=True)
			
			icon_name = f"easy-{orig_id}.png"
			src_icon = self.icons_path / icon_name

			if src_icon.is_file():
				shutil.copy2(src_icon, self.backup_path / icon_name)

			conf_name = f"easy-{orig_id}.json"
			src_conf = self.config_dir / conf_name
			if src_conf.is_file():
				shutil.copy2(src_conf,self.backup_path_config / conf_name)

			return {
				"status": True,
				"msg": "Backup successfully",
				"code": "",
				"data": ""
			}	

		except Exception as e:
			return {
				"status": False,
				"msg": str(e),
				"code": "",
				"data": ""
			}

	#def _make_tmp_site_backup	
			
	def _remove_tmp_site_backup(self,pixbuf_path,remove_backup=None):
	
		if remove_backup and getattr(self,"backup_path",None):
			if self.backup_path.is_dir():
				shutil.rmtree(self.backup_path, ignore_errors=True)

		if pixbuf_path:
			pixbuf = Path(pixbuf_path)
			if pixbuf.is_file():
				pixbuf.unlink(missing_ok=True)

	#def _remove_tmp_site_backup					

	def _restore_site_backup(self,orig_id,site_id):

		orig_icon_name = f"easy-{orig_id}.png"
		orig_icon_dest = self.icons_path / orig_icon_name
		orig_icon_backup = self.backup_path / orig_icon_name

		if not orig_icon_dest.is_file() and orig_icon_backup.is_file():
			shutil.copy2(orig_icon_backup,orig_icon_dest)
			if orig_id != site_id:
				(self.icons_path / f"easy-{site_id}.png").unlink(missing_ok=True)

	#def _restore_site_backup
	
	def _undo_edit_changes(self,orig_id,new_id,rename,icon,systemd_unit=None,is_mount_active=True):
		
		orig_config = self.sites_config.get(orig_id,{})

		if not orig_config and getattr(self,"backup_path_config",None):
			backup_conf = self.backup_path_config / f"easy-{orig_id}.json"

			if backup_conf.is_file():
				with backup_conf.open("r",encoding="utf-8") as fd:
					orig_config = json.load(fd)

		if rename:
			if systemd_unit is not None:
				self._delete_systemd_unit(systemd_unit)

			self._restore_site_backup(orig_id,new_id)

			if (self.net_folder / f"easy-{new_id}").is_dir():
				self._rename_site_folder(orig_id,new_id)
			
			self._create_symlink_folder(orig_id,new_id)

			backup_conf = self.backup_path_config / f"easy-{orig_id}.json"

			if backup_conf.is_file():
				shutil.copy2(backup_conf, self.config_dir / f"easy-{orig_id}.json")
				self._delete_site_conf(new_id,False)
				if orig_config:
					self.sites_config[orig_id] = orig_config

		orig_systemd_unit = orig_config.get("systemdUnit")

		if orig_systemd_unit is not None:
			self._mount_site_content(
					orig_config["sync_folder"],
					orig_config["site_folder"],
					orig_systemd_unit,
					orig_config["auto_mount"],
					is_mount_active
				)

		if icon:
			backup_icon = self.backup_path / f"easy-{orig_id}.png"
			if backup_icon.is_file():
				shutil.copy2(backup_icon, self.icons_path / f"easy-{orig_id}.png")

	#def _undo_edit_changes
				
	def _get_actions_todo(self,info,orig_id,required_sync,pixbuf_path):

		if info["id"] != orig_id:
			return ["rename"]

		actions = []
		orig_config = self.sites_config[orig_id]

		if info["visibility"] != orig_config["visibility"]:
			actions.append("visibility")

		if info["description"] != orig_config["description"]:
			actions.append("site_config")

		if pixbuf_path is not None:
			actions.append("icon")

		if info["sync_folder"] != orig_config["sync_folder"] or (not info["mountUnit"] and required_sync):
			actions.append("sync_content")
		elif info["auto_mount"] != orig_config["auto_mount"]:
			actions.append("manage_auto_mount")

		return actions	

	#def get_actions_todo

	def _create_sites_html(self):

		sites_files = sorted(self.config_dir.glob("easy-*.json")) if self.config_dir.is_dir() else []

		if not sites_files:
			self.sites_html.unlink(missing_ok=True)
			return True

		sites_blocks = []
		for item_path in sites_files:
			if not item_path.is_file():
				continue
			try:
				with item_path.open('r',encoding="utf-8") as fd:
					data = json.load(fd)

				if data.get("visibility"):
					url = html.escape(data["url"],quote=True)
					name = html.escape(data["name"],quote=True)
					icon = html.escape(data["icon"],quote=True)

					sites_blocks.append(
						f'<a href="{url}" title="{name}">\n'
						f'	<div class="cardlink">\n'
						f'		<img class="cardicon" src="icons/{icon}" alt="">\n'
						f'		<div class="cardname">{name}</div>\n'
						f'  </div>\n'
						f'</a>\n'
					)
			except Exception:
				continue

		try:
			template_content = self.sites_template.read_text(encoding="utf-8")
			final_html = template_content.replace("{{SITES}}","".join(sites_blocks))
			self.sites_html.write_text(final_html,encoding="utf-8")
			return True
		except Exception:
			return False
	
	#def _create_sites_html
	
	def _fix_folder_perm(self):
		
		folder = str(self.net_folder)
		acl_rules = ",".join([
			"d:g:www-data:r-x","d:g:sudo:rwx","d:g:10003:rwx",
			"d:g:10001:rwx","d:g:10004:---","d:u::rwx",
			"d:o::---","d:m::rwx","d:g:10003:rwx","g:10001:rwx",
			"g:10004:---","g:www-data:r-x"
		])

		commands = [
			["chown", "-R", "nobody:nogroup", folder],
			["chmod", "-R", "2775", folder],
			["setfacl", "-R", "-m", acl_rules, folder]
		]

		for cmd in commands:
			try:
				subprocess.run(cmd,check=True,capture_output=True,text=True)
			except subprocess.CalledProcessError as e:
				pass
	
	#def _fix_folder_perm

	def _sync_site_content(self,sync_from,dest_path):

		try:
			shutil.copytree(sync_from,dest_path,dirs_exist_ok=True)
			return {
				"status": True,
				"msg": "Content synchronized successfully",
				"code": EasySitesManager.SYNC_CONTENT_SUCCESSFULL,
				"data": ""
			}	
		except Exception as e:
			return {
				"status": False,
				"msg": f"Error sync content {e}",
				"code": EasySitesManager.SYNC_CONTENT_ERROR,
				"data": ""
			}

	#def _sync_site_content

	def _mount_site_content(self,sync_from,dest_path,systemd_unit,auto_mount,start_mount=True):

		ret = self._create_systemd_unit(sync_from,dest_path,systemd_unit)
		if not ret.get("status"):
			return {
				"status": False,
				"msg": ret.get("msg"),
				"code": EasySitesManager.MOUNT_CONTENT_ERROR,
				"data": ""
			}

		ret = self.manage_auto_mount(systemd_unit,auto_mount).get('return')
		if not ret.get("status"):
			return {
				"status": False,
				"msg": ret.get("msg"),
				"code": EasySitesManager.MOUNT_CONTENT_ERROR,
				"data": ""
			}

		if start_mount:
			ret = self.manage_systemd_status(systemd_unit,"start").get('return')

		if not ret.get("status"):
			return {
				"status": False,
				"msg": ret.get("msg"),
				"code": EasySitesManager.MOUNT_CONTENT_ERROR,
				"data": ""
			}
		
		return {
			"status": True,
			"msg": "Mount unit successfully",
			"code": EasySitesManager.MOUNT_CONTENT_SUCCESSFULL,
			"data": ""
		}

	#def _mount_site_content

	def _create_systemd_unit(self,sync_from,dest_path,systemd_unit):

		if systemd_unit is None:
			return {
				"status": False,
				"msg": "Unable to create mount unit",
				"code": EasySitesManager.SYNC_CONTENT_ERROR,
				"data": ""
			}
			
		tmp_file = self.systemd_dest / systemd_unit

		if tmp_file.exists():
			delete_result = self._delete_systemd_unit(systemd_unit)

			if not delete_result.get("status"):
				return delete_result
			
		try:
			shutil.copy(self.systemdUnit_template,tmp_file)
			config_file = configparser.ConfigParser()
			config_file.optionxform = str
			config_file.read(tmp_file,encoding="utf-8")

			what_val = config_file.get("Mount","What").replace("{{ORIG_FOLDER}}",str(sync_from))
			where_val = config_file.get("Mount","Where").replace("{{DEST_FOLDER}}",str(dest_path))

			config_file.set("Mount","What",what_val)
			config_file.set("Mount","Where",where_val)

			with tmp_file.open("w",encoding="utf-8") as fd:
				config_file.write(fd)

			subprocess.run(
				["systemctl","daemon-reload"],
				text=True
			)

			return {
				"status": True,
				"msg": "Mount unit defined successfully",
				"code": "",
				"data": ""
			}
		except (OSError, configparser.Error) as e:
			return {
				"status": False,
				"msg": f"Failed to create systemd unit {e}",
				"code": "",
				"data": ""
			}

	#def _create_systemd_unit

	def _delete_systemd_unit(self,systemd_unit):

		if not systemd_unit:
			return {
				"status": False,
				"msg": "Unable to delete systemd unit: unit name is empty",
				"code": "",
				"data":""
			}

		tmp_file = self.systemd_dest / systemd_unit

		if not tmp_file.exists():
			return {
				"status":True,
				"msg":"Unit does not exist. Nothing to do",
				"code": "",
				"data": ""
			}

		ret = self.manage_systemd_status(systemd_unit,"stop").get('return')

		if not ret.get("status"):
			return ret

		ret = self.manage_auto_mount(systemd_unit,"disable").get('return')

		if not ret.get("status"):
			return ret

		try:
			tmp_file.unlink(missing_ok=True)
			subprocess.run(
				["systemctl","daemon-reload"],
				text=True
			)
		except OSError as e:
			return {
				"status": False,
				"msg": f"Failed to remove systemd unit: {e}",
				"code": "",
				"data": ""
			}
		
		return {
			"status": True,
			"msg": "Delete unit successfully",
			"code": "",
			"data": ""
		}
	
	#def _delete_systemd_unit

	def _get_systemdUnit_status(self,systemd_unit):

		tmp_file = self.systemd_dest / systemd_unit

		if not tmp_file.exists():
			return False

		try:
			result = subprocess.run(["systemctl","is-active","--quiet", systemd_unit],check=False)
			return result.returncode == 0
		except Exception as e:
			return False

	#def _get_systemdUnit_status
	
	def _clean_folder(self):

		folder_to_clean = self.var_folder

		if not folder_to_clean.is_dir():
			return

		for path in folder_to_clean.iterdir():
			if path.is_symlink() and not path.exists():
				try:
					path.unlink(missing_ok=True)
				except OSError:
					continue
					
	#def _clean_folder

	def _build_create_response(self, success:bool, code:int):

		result = {
			"status": success,
			"msg": "Site created successfully" if success else "Unable to create site",
			"code": code,
			"data": ""
		}

		return n4d.responses.build_successful_call_response(result)	

	#def _build_create_response

	def _run_systemctl_action(self,systemd_unit,action,action_codes):

		if action not in action_codes:
			result = {
				"status": False,
				"msg":f"Invalid systemd action: {action}",
				"code": EasySitesManager.EDIT_SITE_ERROR,
				"data": ""
			}

			return n4d.responses.build_successful_call_response(result)

		code_ok, code_error = action_codes[action]
		unit_path = self.systemd_dest / systemd_unit
		
		if not systemd_unit or not isinstance(systemd_unit,str) or not unit_path.exists():
			result = {
				"status": False,
				"msg":f"{action} systemdUnit error: Unit not exists",
				"code": code_error,
				"data": ""
			}

			return n4d.responses.build_successful_call_response(result)

		try:
			subprocess.run(
				["systemctl",action,systemd_unit],
				check=True,
				capture_output=True,
				text=True
			)

			result = {
				"status": True,
				"msg": f"{action} systemdUnit successfully",
				"code": code_ok,
				"data": ""
			}

		except (subprocess.CalledProcessError, OSError) as e:
			error_detail = e.stderr.strip() if isinstance(e,subprocess.CalledProcessError) and e.stderr else str(e)
			result = {
				"status": False,
				"msg": f"{action} systemdUnit error: {error_detail}",
				"code": code_error,
				"data": ""
			}
		
		return n4d.responses.build_successful_call_response(result)

	#def _run_systemctl_action
	

#class EasySitesManager