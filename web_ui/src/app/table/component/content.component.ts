import { ContentChildren, Component, QueryList, ChangeDetectionStrategy } from '@angular/core';
import { GpfTableSubcontentComponent } from './subcontent.component';

@Component({
  selector: 'gpf-table-content',
  template: '',
  changeDetection: ChangeDetectionStrategy.Eager,
  standalone: false
})
export class GpfTableContentComponent extends GpfTableSubcontentComponent {
  @ContentChildren(GpfTableSubcontentComponent) public subcontentChildren: QueryList<GpfTableSubcontentComponent>;
}
