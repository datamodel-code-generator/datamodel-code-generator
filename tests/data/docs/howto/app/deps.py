from typing import Annotated

from fastapi import Depends, Header


def tenant(x_tenant: Annotated[str, Header()] = "public") -> str:
    return x_tenant


TenantDep = Annotated[str, Depends(tenant)]
