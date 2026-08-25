package javaengine;

import java.util.List;

public class ModuleDescriptor {
    public final String key;
    public final String displayName;
    public final String apiEndpoint;
    public final String rootListKey;
    public final String rootItemKey;
    public final String idKey;
    public final String nameKey;
    public final boolean isSubmodule;
    public final String parentEntity;

    public ModuleDescriptor(String key, String displayName, String apiEndpoint, String rootListKey,
                            String rootItemKey, String idKey, String nameKey, boolean isSubmodule, String parentEntity) {
        this.key = key;
        this.displayName = displayName;
        this.apiEndpoint = apiEndpoint;
        this.rootListKey = rootListKey;
        this.rootItemKey = rootItemKey;
        this.idKey = idKey;
        this.nameKey = nameKey;
        this.isSubmodule = isSubmodule;
        this.parentEntity = parentEntity;
    }

    public static final List<ModuleDescriptor> MODULES = List.of(
            new ModuleDescriptor("tags", "Reporting Tags", "reportingtags", "reporting_tags", "tag", "tag_id", "tag_name", false, ""),
            new ModuleDescriptor("units", "Units of Measurement", "units", "units", "unit", "unit_id", "name", false, ""),
            new ModuleDescriptor("locations", "Locations", "locations", "locations", "location", "location_id", "location_name", false, "branch"),
            new ModuleDescriptor("assets", "Fixed Assets", "fixedassets", "fixedassets", "fixedasset", "asset_id", "asset_name", false, "fixed_asset"),
            new ModuleDescriptor("pos", "Purchase Orders Submodules", "purchaseorders", "purchaseorders", "purchaseorder", "purchaseorder_id", "purchaseorder_number", true, "purchaseorder"),
            new ModuleDescriptor("sos", "Sales Orders Submodules", "salesorders", "salesorders", "salesorder", "salesorder_id", "salesorder_number", true, "salesorder"),
            new ModuleDescriptor("invoices", "Invoices Submodules", "invoices", "invoices", "invoice", "invoice_id", "invoice_number", true, "invoice"),
            new ModuleDescriptor("bills", "Bills Submodules", "bills", "bills", "bill", "bill_id", "bill_number", true, "bill"),
            new ModuleDescriptor("prs", "Purchase Requests Submodules", "purchaserequests", "purchaserequests", "purchase_request", "purchase_request_id", "purchase_request_number", true, "purchase_request")
    );
}
