import frappe
from frappe import _
from frappe.model.document import Document

from foss_prom.prom_api.catalog import is_prom_id


class PromItem(Document):
	def validate(self):
		if frappe.db.get_value("Item", self.item_code, "has_variants"):
			frappe.throw(_("Item {0} is a template: link its variants instead.").format(self.item_code))
		self.prom_product_id = (self.prom_product_id or "").strip()
		if self.prom_product_id and not is_prom_id(self.prom_product_id):
			frappe.throw(_("The Prom product ID {0} is not a number.").format(self.prom_product_id))
		self.unique(
			{"prom_store": self.prom_store, "item_code": self.item_code},
			_("Item {0} is already linked to this store."),
			self.item_code,
		)
		if self.prom_product_id:
			self.unique(
				{"prom_store": self.prom_store, "prom_product_id": self.prom_product_id},
				_("Prom product {0} is already linked to another item of this store."),
				self.prom_product_id,
			)

	def unique(self, filters, message, value):
		if frappe.db.exists("Prom Item", {**filters, "name": ("!=", self.name)}):
			frappe.throw(message.format(value))
