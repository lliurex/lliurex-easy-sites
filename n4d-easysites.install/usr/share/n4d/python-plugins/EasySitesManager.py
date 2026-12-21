 
import os
import subprocess
import json
import codecs
import shutil
import n4d.responses
import configparser
import html
from pathlib import Path

class EasySitesManager:

	DELETE_SITE_ERROR=-1
	SYNC_CONTENT_ERROR=-2
	RENAME_SITE_OLD_NOT_EXISTS_ERROR=-3
	RENAME_SITE_PROBLEMS_ERROR=-4
	CREATE_SITE_ICON_ERROR=-5
	CREATE_SYMLINK_FOLDER_ERROR=-6
	READING_CONFIGURATION_FILE_ERROR=-7
	SAVING_SITE_ERROR=-8
	EDIT_SITE_ERROR=-9
	ALL_SITES_REMOVED_ERROR=-10
	ALL_SITE_SHOW_ERROR=-11
	ALL_SITE_HIDE_ERROR=-12
	MOUNT_CONTENT_ERROR=-13
	UNMOUNT_CONTENT_ERROR=-14
	AUTOMOUNT_ENABLE_ERROR=-15
	AUTOMOUNT_DISABLE_ERROR=-16
	SHOW_SITE_ERROR=-17
	HIDE_SITE_ERROR=-18

	ALL_SUCCESSFULL_CODE=0
	EDIT_SITE_SUCCESSFUL=1
	SITE_CREATED_SUCCESSFUL=2
	DELETE_SITE_SUCCESSFUL=3
	ALL_SITES_REMOVED_SUCCESSFUL=4
	ALL_SITES_SHOW_SUCCESSFUL=5
	ALL_SITES_HIDE_SUCCESSFUL=6
	SYNC_CONTENT_SUCCESSFULL=7
	MOUNT_CONTENT_SUCCESSFULL=8
	UNMOUNT_CONTENT_SUCCESSFULL=9
	AUTOMOUNT_ENABLE_SUCCESSFULL=10
	AUTOMOUNT_DISABLE_SUCCESSFULL=11
	SHOW_SITE_SUCCESSFULL=12
	HIDE_SITE_SUCCESSFULL=13

	def __init__(self):

		self.config_dir = Path("/etc/easysites/")
		self.net_folder = Path("/net/server-sync/easy-sites")
		self.var_folder = Path("/var/www/easy-sites/")
		self.icons_path = Path("/var/www/easy-sites/icons")
		self.sites_html = Path("/var/www/easy-sites/sites.html")
		self.systemdDest = Path("/etc/systemd/system")
		self.templates_folder = Path("/usr/share/lliurex-easy-sites/templates")
		self.sites_template = self.templates_folder / sites_template.html
		self.sites_html_template = self.templates_folder / sites.html
		self.systemdUnit_template = self.templates_folder / systemd_mount.template
		self.index_mount_template = self.templates_folder / index_mount_template.html
		
	def read_conf(self):
		
		count_errors = 0
		self._create_dirs()	
		
		if self.config_dir.is_dirs():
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

			except (json.JSONDecodeError, OsError, TypeError):
				count_errors += 1				

		if cont_errors == 0:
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

			with new_file.open("w",encoding="utf-8") as fd:
				json.dump(info,fd,ensure_ascii=False,indent=4)
		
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
				result = self._mount_site_content(info["sync_folder"],info["site_folder"],info["systemdUnit"],info["auto_mount"])
			else:
				result = self._sync_site_content(site_id)

			if not result["status"]:
				return self._build_create_response(False,result["code"])

			result = self.write_conf(info).get('return',None) or {"status": False, "code": EasySitesManager.SAVING_SITE_ERROR}

			if not result["status"]:
				self.delete_site(site_id, systemd_unit)
				return self._build_create_response(False,result["code"])

			self._create_sites_html()
			return self._build_create_responseç(True,result["code"])

		finally:
			self._remove_tmp_site_backup(pixbuf_path)
			self._clean_folder()
			
	#def create_new_site
	
	def edit_site(self,info,pixbuf_path,origId,requiredSync=False):

		actions_todo=self._get_actions_todo(info,origId,requiredSync,pixbuf_path)
		result_backup=self._make_tmp_site_backup(origId)
		error=False
		icon_changed=False
		visible_changed=False
		rename_changed=False
		tmpsystemdUnit=info["systemdUnit"]
		must_write_conf=True		

		if result_backup['status']:
			if "rename" in actions_todo:
				result_rename=self._rename_site(info,pixbuf_path,origId,requiredSync)
				if not result_rename["status"]:
					error=True
					result=result_rename 
				else:
					rename_changed=True
			else:
				if 'sync_content' in actions_todo:
					if info["mountUnit"]:
						result_sync=self._mount_site_content(info["sync_folder"],info["site_folder"],info["systemdUnit"],info["auto_mount"])
					else:
						result_sync=self._sync_site_content(info["sync_folder"],info["site_folder"])	
					if not result_sync["status"]:
						error=True
						result=result_sync
				else:
					if 'manage_auto_mount' in actions_todo:
						result_auto_mount=self.manage_auto_mount(info["systemdUnit"],info["auto_mount"]).get('return',None)
						if not result_auto_mount["status"]:
							error=True
							result=result_auto_mount

					else:
						if 'visibility' in actions_todo:
							must_write_conf=False
							result_visibility=self.change_site_visibility(info).get('return',None)
							result=result_visibility
							if not result["status"]:
								error=True
									
				if not error:
					if "site_config" in actions_todo:
						error=False
					if "icon" in actions_todo:
						result_icon=self._create_site_icon(info["id"],pixbuf_path,origId)	
						if not result_icon['status']:
							error=True
							result=result_icon
						else:
							icon_changed=True
			if error:
				self._remove_tmp_site_backup(pixbuf_path,True)
			else:
				if must_write_conf:
					result_write=self.write_conf(info).get('return',None)
					if result_write['status']:
						result={"status":True,"msg":"","code":EasySitesManager.EDIT_SITE_SUCCESSFUL,"data":""}	
					else:
						self._undo_edit_changes(origId,info,rename_changed,icon_changed,link_changed,info["systemdUnit"])
						result=result_write
		
				self._remove_tmp_site_backup(pixbuf_path,True)

		else:
			self._remove_tmp_site_backup(pixbuf_path,True)
			result={"status":False,"msg":"","code":EasySitesManager.EDIT_SITE_ERROR,"data":""}				

		if result["status"]:
			ret=self._create_sites_html()
			
		self._clean_folder()
		return n4d.responses.build_successful_call_response(result)

	#def edit_site		

	def delete_site(self,siteId,systemdUnit,createHtml=True):

		try:
			abort=False
			if systemdUnit!=None:
				ret=self._delete_systemd_unit(systemdUnit)
				abort=not ret["status"]
			if not abort:
				icon_file="easy-"+siteId+".png"
				icon_file_path=os.path.join(self.icons_path,icon_file)
				if os.path.exists(icon_file_path):
					os.remove(icon_file_path)

				symlink="easy-"+siteId
				symlink_path=os.path.join(self.var_folder,symlink)		
				if os.path.exists(symlink_path):
					os.unlink(symlink_path)

				site_folder="easy-"+siteId
				site_folder_path=os.path.join(self.net_folder,site_folder)	
				if os.path.exists(site_folder_path):
					shutil.rmtree(site_folder_path)

				self._clean_folder()
				return self._delete_site_conf(siteId,createHtml)
			else:
				return n4d.responses.build_successful_call_response(ret)

		except Exception as e:
			print(str(e))
			result={"status":False,"msg":str(e),"code":EasySitesManager.DELETE_SITE_ERROR,"data":""}
			return n4d.responses.build_successful_call_response(result)

	#def delete_site	

	def change_site_visibility(self,info,createHtml=True):

		if info["visibility"]:
			code_ok=EasySitesManager.SHOW_SITE_SUCCESSFULL
			code_error=EasySitesManager.SHOW_SITE_ERROR
		else:
			code_ok=EasySitesManager.HIDE_SITE_SUCCESSFULL
			code_error=EasySitesManager.HIDE_SITE_ERROR

		result=self.write_conf(info).get('return',None)
		
		if result['status']:
			result['code']=code_ok
			if createHtml:
				ret=self._create_sites_html()
		else:
			result['code']=code_error

		return n4d.responses.build_successful_call_response(result)

	#def change_site_visibility

	def delete_all_sites(self):

		countErrors=0

		for item in self.sites_config:
			ret=self.delete_site(self.sites_config[item]["id"],self.sites_config[item]["systemdUnit"],False)
			if not ret["return"]["status"]:
				countErrors+=1

		if countErrors==0:
			result={"status":True,"msg":"All sites removed successfully","code":EasySitesManager.ALL_SITES_REMOVED_SUCCESSFUL,"data":""}
		else:
			result={"status":False,"msg":"All sites removed with errors","code":EasySitesManager.ALL_SITES_REMOVED_ERROR,"data":""}

		ret=self._create_sites_html()

		return n4d.responses.build_successful_call_response(result)

	#def delete_all_sites

	def change_all_sites_visibility(self,visible):

		countErrors=0
		
		for item in self.sites_config:
			info=self.sites_config[item]
			info['visibility']=visible
			result_write=self.write_conf(info).get('return',None)
			if not result_write['status']:
				countErrors+=1
	
		if countErrors==0:
			if visible:
				msgCode=EasySitesManager.ALL_SITES_SHOW_SUCCESSFUL
			else:
				msgCode=EasySitesManager.ALL_SITES_HIDE_SUCCESSFUL
			result={"status":True,"msg":"Changed visibilty of all sites","code":msgCode,"data":""}
		else:
			if visible:
				msgCode=EasySitesManager.ALL_SITE_SHOW_ERROR
			else:
				msgCode=EasySitesManager.ALL_SITE_HIDE_ERROR
			result={"status":False,"msg":"All sites removed with errors","code":msgCode,"data":""}

		ret=self._create_sites_html()

		return n4d.responses.build_successful_call_response(result)

	#def change_all_sites_visibility

	def sync_content(self,siteId,syncFrom):

		if self.sites_config[siteId]["mountUnit"]:
			result=self._mount_site_content(syncFrom,self.sites_config[siteId]["site_folder"],self.sites_config[siteId]["systemdUnit"],self.sites_config[siteId]["auto_mount"])
		else:
			result=self._sync_site_content(syncFrom,self.sites_config[siteId]["site_folder"])

		if syncFrom!=self.sites_config[siteId]["sync_folder"]:
			if result["status"]:
				info=self.sites_config[siteId]
				info["sync_folder"]=syncFrom
				result_write=self.write_conf(info).get("return",None)
				if not result_write["status"]:
					result=result_write

		return n4d.responses.build_successful_call_response(result)

	#def sync_content

	def manage_systemd_status(self,systemdUnit,action):

		if action=="start":
			code_ok=EasySitesManager.MOUNT_CONTENT_SUCCESSFULL
			code_error=EasySitesManager.MOUNT_CONTENT_ERROR
		else:
			code_ok=EasySitesManager.UNMOUNT_CONTENT_SUCCESSFULL
			code_error=EasySitesManager.UNMOUNT_CONTENT_ERROR
		
		if os.path.exists(os.path.join(self.systemdDest,systemdUnit)):
			tmpSystemdUnit="'%s'"%systemdUnit
			cmd="systemctl %s %s"%(action,tmpSystemdUnit)
			try:
				p=subprocess.run(cmd,shell=True,check=True)
				result={"status":True,"msg":"%s systemdUnit successfully"%action,"code":code_ok,"data":""}
			except subprocess.CalledProcessError as e:
				result={"status":False,"msg":"%s systemdUnit error:%s"%(action,str(e)),"code":code_error,"data":""}
		else:
			result={"status":False,"msg":"%s systemdUnit error: Unit not exists%s"%action,"code":code_error,"data":""}

		return n4d.responses.build_successful_call_response(result)
	
	#def manage_systemd_status

	def manage_auto_mount(self,systemdUnit,auto_mount):

		if auto_mount=="enable":
			code_ok=EasySitesManager.AUTOMOUNT_ENABLE_SUCCESSFULL
			code_error=EasySitesManager.AUTOMOUNT_ENABLE_ERROR
		else:
			code_ok=EasySitesManager.AUTOMOUNT_DISABLE_SUCCESSFULL
			code_error=EasySitesManager.AUTOMOUNT_DISABLE_ERROR

		if os.path.exists(os.path.join(self.systemdDest,systemdUnit)):
			tmpSystemdUnit="'%s'"%systemdUnit
			cmd="systemctl %s %s"%(auto_mount,tmpSystemdUnit)
			try:
				p=subprocess.run(cmd,shell=True,check=True)
				result={"status":True,"msg":"%s systemdUnit successfully"%auto_mount,"code":code_ok,"data":""}
			except subprocess.CalledProcessError as e:
				result={"status":False,"msg":"%s systemdUnit error:%s"%(auto_mount,str(e)),"code":code_error,"data":""}
		else:
			result={"status":False,"msg":"%s systemdUnit error: Unit not exits%s"%autoRunr,"code":code_error,"data":""}

		return n4d.responses.build_successful_call_response(result)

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

	def _delete_site_conf(self,siteId,createHtml=True):

		conf_file = f"easy-{siteId}.json"		
		conf_file_path = self.config_dir / conf_file	

		try:
			conf_file.unlink(missing_ok=True)
			status = True
			msg = "Conf site delete successfully"
			code = EasySitesManager.DELETE_SITE_SUCCESSFUL	

			if createHtml:
				self._create_sites_html()

		except Exception as e:
			status = False
			msg = f"Unabled to delete site config: {e}"
			code = EasySitesManager.DELETE_SITE_ERROR

		result = {"status": status, "msg": msg, "code": code}

		return n4d.responses.build_successful_call_response(result)	
	
	#def _delete_site_conf

	def _create_new_site_folder(self,siteId,mountUnit):

		try:
			new_site = f"easy-{siteId}"
			new_site_path = self.net_folder / new_site

			new_site_path.mkdir(parents=True,exist_ok=True)

			if mountUnit:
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

	def _rename_site(self,info,pixbuf_path,origId,requiredSync):

		new_id = info["id"]
		orig_systemd_unit = self.sites_config[origId].get("systemdUnit")
		is_mount_active = False

		if orig_systemd_unit is not None:
			is_mount_active = self._get_systemdUnit_status(orig_systemd_unit)
			result_unmount = self._delete_systemd_unit(orig_systemd_unit)

			if not result_unmount["status"]:
				return result_unmount
		
		result_rename_folder = self._rename_site_folder(new_id,origId)
		if not result_rename_foler["status"]:
			return result_rename_folder

		steps = [
			lambda: self._create_site_icon(new_id,pixbuf_path,origId)
			lambda: self._create_symlink_folder(new_id,origId)
		]

		if info["mountUnit"]:
			steps.append(
				lambda: self._mount_site_content(info["sync_folder"],info["site_folder"],info["systemdUnit"],info["auto_mount"])
			)
		elif requiredSync:
			steps.append(
				lambda: self._sync_site_content(info["sync_folder"],info["site_folder"])
			)

		for step in steps:
			result = step()
			if not result["status"]:
				self._undo_edit_changes(origId,new_id,True,False,False,info["systemdUnit"],is_mount_active)
				return result

		return self._delete_site_conf(origId).get('return',None)	
					
	#def_rename_site

	def _rename_site_folder(self,siteId,origId):

		orig_site = self.net_folder / f"easy-{origId}"
		new_site = self.net_folder / f"easy-{siteId}"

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

	def _create_site_icon(self,siteId,pixbuf_path,origId=None):

		try:
			new_icon_path = self.icons_path / f"easy-{siteId}.png"
			src_icon = Path(pixbuf_path)

			if src_icon.resolve() != new_icon_path.resolve():
				shutil.copy2(src_icon,new_icon_path)

			if origId is not None and siteId != origId:
				old_icon_path = self.icons_path / f"easy-{origId}.png"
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

	def _create_symlink_folder(self,siteId,origId=None):

		try:
			if siteId != origId:
				new_symlink = f"easy-{siteId}"	
				new_symlink_path = self.var_folder / new_symlink
				source_symlink_path = self.net_folder / new_symlink

				new_symlink_path.symlink(source_symlink_path,target_is_directory=True)

				if origId is not None:
					old_symlink = "easy-"+origId
					old_symlink_path = self.var_folder / f"easy-{origId}"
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

	def _make_tmp_site_backup(self,origId):

		self.backup_path = Path("/tmp") / f"easy-site-{origId}"
		self.backup_path_config = self.backup_path / "config"

		try:
			self.backup_path_config.mkdir(parents=True, exist_ok=True)
			
			icon_name = f"easy-{origId}.png"
			src_icon = self.icons_path / icon_name

			if src_icon.is_file():
				shutil.copy2(src_icon, self.backup_path / icon_name)

			conf_name = f"easy-{origId}.json"
			src_conf = self.backup_path_config / conf_name
			if src_conf.is_file():
				shutil.copy2(src_conf,self.backup_path_config / conf_name)

			return {
				"status": True,
				"msg": "Backup successfully",
				"code": "",
				"data": ""
			}	

		except Exception as 
			result {
				"status": False,
				"msg": str(e),
				"code": "",
				"data": ""
			}

	#def _make_tmp_site_backup	
			
	def _remove_tmp_site_backup(self,pixbuf_path,removebackup=None):
	
		if removebackup and getattr(self,"backup_path",None):
			if backup_path.is_dir():
				shutil.rmtree(self.backup_path, ignore_errors=True)

		if pixbuf_path:
			pixbuf = Path(pixbuf_path)
			if pixbuf.is_file():
				pixbuf.unlink(missing_ok=True)

	#def _remove_tmp_site_backup					

	def _restore_site_backup(self,origId,siteId):

		orig_icon_name = f"easy-{origId}.png"
		orig_icon_dest = self.icons_path / orig_icon_name
		orig_icon_backup = self.backup_path / orig_icon_name

		if not orig_icon_dest.is_file() and not orig_icon_backup.is_file():
			shutil.copy2(orig_icon_backup,orig_icon_dest)
			if origid != siteId:
				(self.icons_path / f"easy-{siteId}.png").unlink(missing_ok=True)

	#def _restore_site_backup
	
	def _undo_edit_changes(self,origId,newId,rename,icon,link,systemdUnit=None,is_mount_active=True):
		
		if rename:
			self._restore_site_backup(origId,newId)
			self._rename_site_folder(origId,newId)
			self._create_symlink_folder(origId,newId)

			backup_conf = self.backup_path_config / f"easy-{origId}.json"

			if backup_conf.is_file():
				shutil.copy2(backup_conf, self.config_dir / f"easy-{origId}.json")

			orig_config = self.sites_config.get(origid,{})
			orig_systemd_unit = orig_config.get("systemdUnit")

			if orig_systemd_unit is not None:
				self._delete_systemd_unit(orig_systemd_unit)
				self._mount_site_content(orig_config["sync_folder"],orig_config["site_folder"],orig_systemd_unit,orig_config["auto_mount"],is_mount_active)

		if icon:
			backup_icon = self.backup_path / f"easy-{origId}.png"
			if backup_icon.is_file():
				shutil.copy2(backup_icon, self.icons_path / f"easy-{origId}.png")
		if link:
			backup_link = self.backup_path / f"easy-{origId}.json"
			if backup_link.is_file():
				shutil.copy2(backup_link, self.links_path / f"easy-{origId}.json")
			
	#def _undo_edit_changes
				
	def _get_actions_todo(self,info,origId,requiredSync,pixbuf_path):

		if info["id"] != origid:
			return ["rename"]

		actions = []
		orig_config = self.sites_config[origId]

		if info["visibility"] != orig_config["visibility"]:
			actions.append("visibility")

		if info["description"] != orig_config["description"]:
			actions.append("site_config")

		if pixbuf_path is not None:
			actions.append("icon")

		if info["sync_folder"] != orig_config["sync_folder"] or (not info["mountUnit"] and requiredSync):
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
						f'<a href="{url}"" title="{name}">\n'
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

	def _sync_site_content(self,syncFrom,destPath):

		try:
			shutil.copytree(syncFrom,destPath,dirs_exist_ok=True)
			result={"status":True,"msg":"Content synchronized successfully","code":EasySitesManager.SYNC_CONTENT_SUCCESSFULL,"data":""}	
		except Exception as e:
			result={"status":False,"msg":str(e),"code":EasySitesManager.SYNC_CONTENT_ERROR,"data":""}

		return result

	#def _sync_site_content

	def _mount_site_content(self,syncFrom,destPath,systemdUnit,auto_mount,start_mount=True):

		ret=self._create_systemd_unit(syncFrom,destPath,systemdUnit)
		if ret["status"]:
			ret=self.manage_auto_mount(systemdUnit,auto_mount).get('return',None)
			if ret["status"]:
				if start_mount:
					ret=self.manage_systemd_status(systemdUnit,"start").get('return',None)

		if ret["status"]:
			result={"status":True,"msg":"Mount unit successfully","code":EasySitesManager.MOUNT_CONTENT_SUCCESSFULL,"data":""}
		else:
			result={"status":False,"msg":ret["msg"],"code":EasySitesManager.MOUNT_CONTENT_ERROR,"data":""}

		return result

	#def mount_site_content

	def _create_systemd_unit(self,syncFrom,destPath,systemdUnit):

		if systemdUnit !=None:
			tmpFile=os.path.join(self.systemdDest,systemdUnit)
			abort=False
			if os.path.exists(tmpFile):
				result=self._delete_systemd_unit(systemdUnit)
				abort=not result["status"]
			
			if not abort:
				shutil.copy(self.systemdUnit_template,tmpFile)
				configFile=configparser.ConfigParser()
				configFile.optionxform=str
				configFile.read(tmpFile)
				tmpCommand=configFile.get("Mount","What")
				tmpCommand=tmpCommand.replace("{{ORIG_FOLDER}}",syncFrom)
				configFile.set("Mount","What",tmpCommand)
				tmpCommand=configFile.get("Mount","Where")
				tmpCommand=tmpCommand.replace("{{DEST_FOLDER}}",destPath)
				configFile.set("Mount","Where",tmpCommand)
				with open(tmpFile,'w') as fd:
					configFile.write(fd)
				
				result={"status":True,"msg":"Mount unit defined successfully","code":"","data":""}	
		else:
			result={"status":False,"msg":"Unable to create mount unit","code":EasySitesManager.SYNC_CONTENT_ERROR,"data":""}
			
		return result

	#def _create_sytemd_unit

	def _delete_systemd_unit(self,systemdUnit):

		if systemdUnit!=None:
			tmpFile=os.path.join(self.systemdDest,systemdUnit)
			if os.path.exists(tmpFile):
				ret=self.manage_systemd_status(systemdUnit,"stop").get('return',None)
				if ret["status"]:
					ret=self.manage_auto_mount(systemdUnit,"disable").get('return',None)
					if ret["status"]:
						os.remove(tmpFile)
					else:
						return ret
				else:
					return ret
	
		result={"status":True,"msg":"Delete unit successfully","code":"","data":""}

		return result
	
	#def _delete_systemd_unit

	def _get_systemdUnit_status(self,systemdUnit):

		if os.path.exists(os.path.join(self.systemdDest,systemdUnit)):
			try:
				result=subprocess.run(["systemctl","is-active","--quiet", systemdUnit])
				if result.returncode==0:
					return True
				else:
					return False
			except Exception as e:
				return False

	#def _get_systemdUnit_status
	
	def _clean_folder(self):
		
		if os.path.exists(self.var_folder):
			try:
				folder_to_clean=Path(self.var_folder)
				for path in folder_to_clean.iterdir():
					if path.is_symlink() and not path.exists():
						path.unlink(missing_ok=True)
			except:
				pass
					
	#def _clean_folder

	def _build_create_response(self, succcess:bool, code:int):

		result = {
			"status": succcess,
			"msg": "Site created successfully" if succcess else "Unable to create site",
			"code": code,
			"data": ""
		}

		return n4d.build_successful_call_response(result)

	#def _build_create_response
	

#class SiteManager					
	
